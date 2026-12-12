# hotdocs-criterion: sha256:8b17aab486491ab6f04cd4332e08a3473fa3945147eaad92a6beeccbb1fe91a5
import hashlib
import importlib.util
import json
import os
import stat
import sys
import types as pytypes
from pathlib import Path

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


def _load_dependency(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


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
        return "DECIMAL" + logical.strip()[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "date":
        return "DATE"
    if t == "boolean":
        return "BOOLEAN"
    if t in ("float64", "double"):
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_004_conversation_only_build(tmp_path, monkeypatch, capsys):
    import duckdb

    gen = _gen_dir()
    repo_root = str(gen.parent)

    workspace = tmp_path / "ws"
    workspace.mkdir()
    sources_dir = workspace / "sources"
    sources_dir.mkdir()
    vtt_path = sources_dir / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    # Build the conversation model for the same source, to create its tables.
    conversation_pipeline = _load_dependency(gen, "conversation-pipeline")
    source = pytypes.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    fresh_ledger = tmp_path / "ledger_fixture"
    fresh_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model=None,
        ledger_dir=str(fresh_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")
    entity_types = field(conv_model, "entity_types")
    assert entity_types

    con = duckdb.connect(str(duckdb_path))
    try:
        for entity in entity_types:
            name = field(entity, "name")
            cols = []
            for f in field(entity, "fields"):
                cols.append('"' + field(f, "name") + '" ' + _duckdb_type(field(f, "type")))
            con.execute(
                'CREATE TABLE IF NOT EXISTS main."' + name + '" (' + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    lines = captured.out.splitlines()
    assert len(lines) >= 4, captured.out
    assert lines[0] == "Read 0 table(s) from 0 source(s); skipped 0 source(s) of other kinds"
    assert lines[1] == (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    )
    assert lines[2] == "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert lines[3].startswith("Model: 15 entities, 14 relationships -> ")

    con = duckdb.connect(str(duckdb_path))
    try:
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "We ship Friday."

    logged = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l]
    assert logged == ["compile", "plan", "apply", "test"]