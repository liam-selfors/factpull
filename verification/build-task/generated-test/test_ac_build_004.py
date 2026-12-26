# hotdocs-criterion: sha256:943d0ee80e7ac42911933134c48a5a9a37a1e2043687a9906cdc26a0ac58e930
import hashlib
import importlib.util
import json
import os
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


def _dependency(slug):
    module_name = slug.replace("-", "_")
    local = Path(os.getcwd()) / "gen" / slug
    if local.is_dir():
        base = local
    else:
        gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
        base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _duckdb_type(logical):
    t = str(logical).strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def _quote(name):
    return '"' + str(name).replace('"', '""') + '"'


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def _write_fake_dmt(tmp_path, log, template):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        + "import os, shutil, sys\n"
        + "LOG = " + repr(str(log)) + "\n"
        + "TEMPLATE = " + repr(str(template)) + "\n"
        + "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        + "    fh.write(cmd + '\\n')\n"
        + "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        + "    target = None\n"
        + "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        + "        for line in fh:\n"
        + "            s = line.strip()\n"
        + "            if s.startswith('path:'):\n"
        + "                p = s[5:].strip()\n"
        + "                if len(p) >= 2 and p[0] == p[-1] and p[0] in ('\"', \"'\"):\n"
        + "                    q = p[0]\n"
        + "                    p = p[1:-1]\n"
        + "                    if q == \"'\":\n"
        + "                        p = p.replace(\"''\", \"'\")\n"
        + "                target = p\n"
        + "                break\n"
        + "    if target:\n"
        + "        shutil.copyfile(TEMPLATE, target)\n"
        + "if cmd == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_004_conversation_only_build(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(VTT.encode("utf-8"))
    duckdb_path = tmp_path / "factpull.duckdb"
    (w / "factpull.toml").write_text(
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n[model]\n"
        + "provider = \"none\"\n"
        + "\n[output]\n"
        + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    # The conversation model for the same source, with model None and a fresh ledger dir.
    cp = _dependency("conversation-pipeline")
    probe_source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path.resolve()),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    probe_ledger = tmp_path / "probe_ledger"
    probe_ledger.mkdir()
    probe_cache = tmp_path / "probe_llm"
    probe_cache.mkdir()
    conv = cp.build_conversations(
        [probe_source],
        model=None,
        cache_dir=str(probe_cache),
        ledger_dir=str(probe_ledger),
        now="2026-01-01T00:00:00Z",
    )
    conv_model = field(conv, "model")
    entity_types = list(field(conv_model, "entity_types"))
    relationships = list(field(conv_model, "relationships"))
    n_entities = len(entity_types)
    n_relationships = len(relationships)
    assert n_entities > 0

    # Template DuckDB with every table the conversation model names.
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote(field(f, "name")) + " " + _duckdb_type(field(f, "type")))
            con.execute("CREATE TABLE main." + _quote(field(et, "name")) + " (" + ", ".join(cols) + ")")
    finally:
        con.close()

    log = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out
    lines = out.splitlines()

    assert code == 0, out
    assert len(lines) >= 4, out
    assert lines[0] == "Read 0 table(s) from 0 source(s); skipped 0 source(s) of other kinds"
    assert lines[1] == "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    assert lines[2] == "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert lines[3].startswith(
        "Model: " + str(n_entities) + " entities, " + str(n_relationships) + " relationships -> "
    ), lines[3]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert rows == [("We ship Friday.",)]

    logged = [line for line in log.read_text(encoding="utf-8").splitlines() if line]
    assert logged == ["compile", "plan", "apply", "test"]