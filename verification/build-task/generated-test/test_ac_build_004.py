# hotdocs-criterion: sha256:480c8705ebf173a5ef09f503092cdc5aaaadaec1f652410efb0fc67ac64153a5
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


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_conversation_pipeline(gen):
    base = gen / "conversation-pipeline"
    flat = base / "conversation_pipeline.py"
    path = flat if flat.is_file() else base / "conversation_pipeline" / "__init__.py"
    return load_module(str(path), "conversation_pipeline")


def _duckdb_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):].upper()
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "date":
        return "DATE"
    if t == "boolean":
        return "BOOLEAN"
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_004_conversation_only_build(tmp_path, monkeypatch, capsys):
    gen = _gen_dir()
    repo_root = str(gen.parent)

    # Workspace
    w = tmp_path / "ws"
    sources_dir = w / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    dmt_script = tmp_path / "fake_dmt.sh"
    script = (
        "#!/bin/sh\n"
        + 'echo "$1" >> ' + repr(str(dmt_log)) + "\n"
        + 'if [ "$1" = "test" ]; then\n'
        + "  echo " + repr("Tests: 1 passed, 0 failed, 0 errored") + "\n"
        + "fi\n"
        + "exit 0\n"
    )
    dmt_script.write_text(script, encoding="utf-8")
    dmt_script.chmod(dmt_script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))

    # Build the conversation model for the same source, model None, fresh ledger dir
    cp = _load_conversation_pipeline(gen)
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(VTT_TEXT.encode("utf-8")).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "test_ledger"
    ledger_dir.mkdir()
    conv = cp.build_conversations(
        [source],
        model=None,
        cache_dir=str(tmp_path / "test_llm"),
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")

    con = duckdb.connect(str(duckdb_path))
    try:
        for entity in field(conv_model, "entity_types"):
            cols = []
            for f in field(entity, "fields"):
                cols.append(_quote_ident(field(f, "name")) + " " + _duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + _quote_ident(field(entity, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    captured = capsys.readouterr()
    assert rc == 0, captured.err

    lines = captured.out.splitlines()
    assert len(lines) >= 4, captured.out
    assert lines[0] == "Read 0 table(s) from 0 source(s); skipped 0 source(s) of other kinds"
    assert lines[1] == "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    assert lines[2] == "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert lines[3].startswith("Model: 17 entities, 15 relationships -> "), lines[3]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert rows == [("We ship Friday.",)]

    logged = [ln.strip() for ln in dmt_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
    expected = ["compile", "plan", "apply", "test"]
    it = iter(logged)
    assert all(any(entry == want for entry in it) for want in expected), logged