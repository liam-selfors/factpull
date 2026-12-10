# hotdocs-criterion: sha256:e8f98d88972256890204e734d2fda9ca604c9b948eaf1b39c8e2e1b14697d6cd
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


def _load_conversation_pipeline():
    gen = _gen_dir()
    base = gen / "conversation-pipeline"
    flat = base / "conversation_pipeline.py"
    path = flat if flat.is_file() else base / "conversation_pipeline" / "__init__.py"
    existing = sys.modules.get("conversation_pipeline")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing, gen.parent
    return load_module(str(path), "conversation_pipeline"), gen.parent


def _duckdb_type(logical):
    t = logical.strip()
    low = t.lower()
    if low == "string" or low.startswith("string("):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low == "integer":
        return "INTEGER"
    if low.startswith("decimal("):
        return "DECIMAL" + t[len("decimal"):]
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "timestamp":
        return "TIMESTAMP"
    if low == "boolean":
        return "BOOLEAN"
    if low == "date":
        return "DATE"
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    sources = workspace / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (sources / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_bytes = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(vtt_bytes)

    db_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(db_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake dmt
    log_path = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    script = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(str(log_path)) + ", 'a') as f:\n"
        "    f.write((sys.argv[1] if len(sys.argv) > 1 else '') + '\\n')\n"
        "if len(sys.argv) > 1 and sys.argv[1] == " + repr("test") + ":\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    dmt_path.write_text(script, encoding="utf-8")
    dmt_path.chmod(dmt_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Conversation model, built by the test from the real pipeline
    cp, tool_root = _load_conversation_pipeline()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    probe_ledger = tmp_path / "probe_ledger"
    probe_ledger.mkdir()
    conv = cp.build_conversations(
        [source],
        model=None,
        reserved=["t", "t_2", "t_3"],
        ledger_dir=str(probe_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(tool_root),
    )
    conv_model = field(conv, "model")
    entity_types = list(field(conv_model, "entity_types"))
    assert entity_types, "conversation model names no entity"

    con = duckdb.connect(str(db_path))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _quote(name) + " (" + _quote("id") + " BIGINT)")
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote(field(f, "name")) + " " + _duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    lines = captured.out.splitlines()
    assert len(lines) >= 4, captured.out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), lines[0]
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), lines[1]
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), lines[2]
    assert lines[3].startswith("Model: 18 entities, "), lines[3]

    con = duckdb.connect(str(db_path))
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT COUNT(*) FROM main." + _quote(name)).fetchone()[0]
            assert count == 1, name
        rows = con.execute("SELECT " + _quote("text") + " FROM main." + _quote("message")).fetchall()
        assert len(rows) == 1
        assert rows[0][0] == "We ship Friday."
    finally:
        con.close()