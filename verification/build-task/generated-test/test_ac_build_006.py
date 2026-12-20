# hotdocs-criterion: sha256:9175207b2ac54b1c3d8d1fd3df87a4b2a50f1c60dac6438dcc72015aba6d80b7
import hashlib
import importlib.util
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


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_conversation_pipeline(tool_root):
    base = tool_root / "gen" / "conversation-pipeline"
    flat = base / "conversation_pipeline.py"
    path = flat if flat.is_file() else base / "conversation_pipeline" / "__init__.py"
    existing = sys.modules.get("conversation_pipeline")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "conversation_pipeline")


def _duck_type(logical):
    t = logical.strip()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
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
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def _q(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    tool_root = _tool_root()

    # Workspace
    ws = tmp_path / "ws"
    src = ws / "sources"
    (src / "sub1").mkdir(parents=True)
    (src / "sub2").mkdir(parents=True)
    (src / "t.csv").write_bytes(b"id\n1\n")
    (src / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (src / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_bytes = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n".encode("utf-8")
    (src / "standup.vtt").write_bytes(vtt_bytes)

    duckdb_path = str(tmp_path / "out.duckdb")
    toml_text = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n[output]\n"
        + "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    dmt_src = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(str(dmt_log)) + ", 'a') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'test':\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    dmt_path.write_text(dmt_src, encoding="utf-8")
    dmt_path.chmod(dmt_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Conversation model from the real pipeline
    cp = _load_conversation_pipeline(tool_root)
    vtt_source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(src / "standup.vtt"),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_tmp = tmp_path / "fresh_ledger"
    ledger_tmp.mkdir()
    conv = cp.build_conversations(
        [vtt_source],
        model=None,
        reserved=["t", "t_2", "t_3"],
        ledger_dir=str(ledger_tmp),
        now="2026-01-01T00:00:00Z",
        repo_root=str(tool_root),
    )
    conv_model = field(conv, "model")

    # Pre-create tables in DuckDB
    con = duckdb.connect(duckdb_path)
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _q(name) + " (" + _q("id") + " BIGINT)")
        for et in field(conv_model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(_q(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute("CREATE TABLE main." + _q(field(et, "name")) + " (" + ", ".join(cols) + ")")
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=str(tool_root))
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    lines = captured.out.splitlines()
    assert len(lines) >= 4, captured.out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), captured.out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), captured.out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), captured.out
    assert lines[3].startswith("Model: 20 entities, "), captured.out

    con = duckdb.connect(duckdb_path)
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT count(*) FROM main." + _q(name)).fetchone()[0]
            assert count == 1, name
        rows = con.execute("SELECT " + _q("text") + " FROM main." + _q("message")).fetchall()
        assert len(rows) == 1
        assert rows[0][0] == "We ship Friday."
    finally:
        con.close()