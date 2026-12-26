# hotdocs-criterion: sha256:8ab44739542f442cf6772b38e93f2e82fb6644e2972b494bece87e964d53c544
import hashlib
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import duckdb

import build_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _duck_type(logical):
    t = logical.strip()
    low = t.lower()
    if low.startswith("string"):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    m = re.match(r"decimal\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)", low)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
    if low == "decimal":
        return "DECIMAL(18,3)"
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "timestamp":
        return "TIMESTAMP"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low == "boolean":
        return "BOOLEAN"
    if low == "date":
        return "DATE"
    if low == "float32":
        return "FLOAT"
    if low == "float64":
        return "DOUBLE"
    return "VARCHAR"


def _q(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    repo_root = str(_gen_dir().parent)

    w = tmp_path / "w"
    src = w / "sources"
    (src / "sub1").mkdir(parents=True)
    (src / "sub2").mkdir(parents=True)
    (src / "t.csv").write_bytes(b"id\n1\n")
    (src / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (src / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    (src / "standup.vtt").write_bytes(vtt)

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        + 'paths = ["sources"]\n'
        + "\n[model]\n"
        + 'provider = "none"\n'
        + "\n[output]\n"
        + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # The conversation model, from conversation-pipeline itself.
    source_discovery = _load_dep("source-discovery")
    conversation_pipeline = _load_dep("conversation-pipeline")
    vtt_path = src / "standup.vtt"
    conv_source = source_discovery.Source(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    probe_ledger = tmp_path / "probe-ledger"
    probe_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [conv_source],
        model=None,
        reserved=["t", "t_2", "t_3"],
        ledger_dir=str(probe_ledger),
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")
    entity_types = list(field(conv_model, "entity_types"))
    e_count = len(entity_types)

    # Template DuckDB file with every table.
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _q(name) + " (" + _q("id") + " BIGINT)")
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(_q(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute("CREATE TABLE main." + _q(field(et, "name")) + " (" + ", ".join(cols) + ")")
    finally:
        con.close()

    # Fake dmt.
    log = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt.py"
    text = (
        "#!" + sys.executable + "\n"
        + "import os, shutil, sys, json\n"
        + "LOG = " + repr(str(log)) + "\n"
        + "TEMPLATE = " + repr(str(template)) + "\n"
        + "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        + "    fh.write(cmd + '\\n')\n"
        + "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        + "    path = None\n"
        + "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        + "        for line in fh:\n"
        + "            s = line.strip()\n"
        + "            if s.startswith('path:'):\n"
        + "                path = s[5:].strip().strip(\"'\").strip('\"')\n"
        + "    if path:\n"
        + "        shutil.copyfile(TEMPLATE, path)\n"
        + "if cmd == 'plan':\n"
        + "    os.makedirs('target', exist_ok=True)\n"
        + "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as fh:\n"
        + "        fh.write(json.dumps({'steps': []}))\n"
        + "if cmd == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    script.write_text(text, encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()

    assert rc == 0, out + "\n" + err
    lines = out.splitlines()
    assert len(lines) >= 4, out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), out
    assert lines[3].startswith("Model: " + str(3 + e_count) + " entities, "), out

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            n = con.execute("SELECT count(*) FROM main." + _q(name)).fetchone()[0]
            assert n == 1, name
        rows = con.execute("SELECT " + _q("text") + " FROM main." + _q("message")).fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "We ship Friday."