# hotdocs-criterion: sha256:9be2221d61afad775ce593bb51f4d3f93ce851e4bc33a2f48a50c2ec78ff4900
import hashlib
import importlib.util
import os
import re
import stat
import sys
import types
from pathlib import Path

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    base = gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def duckdb_type(logical):
    t = logical.strip().lower()
    if t == "string" or t.startswith("string("):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    m = re.match(r"^decimal\((\d+)\s*,\s*(\d+)\)$", t)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
    if t == "decimal":
        return "DECIMAL(38,10)"
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t == "float32":
        return "FLOAT"
    if t == "float64":
        return "DOUBLE"
    if t == "json":
        return "JSON"
    return "VARCHAR"


def qi(name):
    return '"' + name.replace('"', '""') + '"'


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os, shutil, sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log, template


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    repo_root = str(gen_dir().parent)

    w = tmp_path / "w"
    sources = w / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "sub1" / "t.csv").write_text("id\n2\n", encoding="utf-8")
    (sources / "sub2" / "t.csv").write_text("id\n3\n", encoding="utf-8")
    (sources / "standup.vtt").write_text(VTT, encoding="utf-8")

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + '"' + str(duckdb_path).replace("\\", "\\\\").replace('"', '\\"') + '"' + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    script, log, template = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    # Build the conversation model the way the build does, for standup.vtt.
    conversation_pipeline = load_dependency("conversation-pipeline")
    vtt_path = sources / "standup.vtt"
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    probe_ledger = tmp_path / "probe_ledger"
    probe_ledger.mkdir()
    probe_cache = tmp_path / "probe_cache"
    probe_cache.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model=None,
        cache_dir=str(probe_cache),
        reserved=["t", "t_2", "t_3"],
        ledger_dir=str(probe_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")
    entity_types = list(field(conv_model, "entity_types"))
    assert entity_types

    con = duckdb.connect(str(template))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + qi(name) + " (id BIGINT)")
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(qi(field(f, "name")) + " " + duckdb_type(field(f, "type")))
            con.execute("CREATE TABLE main." + qi(field(et, "name")) + " (" + ", ".join(cols) + ")")
    finally:
        con.close()

    code = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out = capsys.readouterr()
    assert code == 0, out.out + "\n" + out.err

    lines = out.out.splitlines()
    assert len(lines) >= 4, out.out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), out.out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), out.out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), out.out
    assert lines[3].startswith("Model: 21 entities, "), out.out

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            n = con.execute("SELECT count(*) FROM main." + qi(name)).fetchone()[0]
            assert n == 1, name
        rows = con.execute("SELECT " + qi("text") + " FROM main." + qi("message")).fetchall()
        assert len(rows) == 1
        assert rows[0][0] == "We ship Friday."
    finally:
        con.close()