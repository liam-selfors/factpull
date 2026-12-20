# hotdocs-criterion: sha256:8413863c1b9de3dbad9a28d76d3abbe78563409891d45243cc3ad5a03bab4294
import hashlib
import importlib.util
import json
import os
import stat
import sys
import types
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

CLAUDE_OUTPUT = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": ['
    '{"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday", '
    '"quote": "ship Friday", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "x", '
    '"quote": "absent", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "y", '
    '"quote": "Friday", "confidence": 0.1}]}}'
)


def make_executable(path, source):
    path.write_text(source, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def duckdb_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return "DECIMAL" + logical.strip()[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    if t == "json":
        return "VARCHAR"
    return "VARCHAR"


def test_ac_build_007_conversation_counts_and_two_ledger_runs(tmp_path, monkeypatch, capsys):
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    tool_root = str(gen.parent)

    # Workspace
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        + "provider = " + repr("anthropic") + "\n"
        + "\n[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake Claude
    claude = tmp_path / "fake_claude.py"
    claude_src = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "try:\n"
        + "    sys.stdin.read()\n"
        + "except Exception:\n"
        + "    pass\n"
        + "sys.stdout.write(" + repr(CLAUDE_OUTPUT) + " + '\\n')\n"
        + "sys.exit(0)\n"
    )
    make_executable(claude, claude_src)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt.py"
    dmt_src = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(str(dmt_log)) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'test':\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    make_executable(dmt, dmt_src)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # Build the conversation model with the real pipeline to create the tables
    cp_base = gen / "conversation-pipeline"
    cp_path = (
        cp_base / "conversation_pipeline.py"
        if (cp_base / "conversation_pipeline.py").is_file()
        else cp_base / "conversation_pipeline" / "__init__.py"
    )
    conversation_pipeline = load_module(str(cp_path), "conversation_pipeline")

    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(VTT_TEXT.encode("utf-8")).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    pre_ledger = tmp_path / "pre_ledger"
    pre_ledger.mkdir()
    pre_cache = tmp_path / "pre_cache"
    pre_cache.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=str(pre_cache),
        passes=2,
        ledger_dir=str(pre_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=tool_root,
    )
    conv_model = field(conv, "model")

    import duckdb

    con = duckdb.connect(str(duckdb_path))
    try:
        for et in field(conv_model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append('"' + field(f, "name") + '" ' + duckdb_type(field(f, "type")))
            con.execute(
                'CREATE TABLE IF NOT EXISTS "main"."' + field(et, "name") + '" ('
                + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    # Run
    build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out
    lines = out.splitlines()

    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, "
        "2 rejected (low_confidence 1, span_not_found 1)"
    ) in lines, out
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in lines, out

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file()
    runs = [
        json.loads(line)
        for line in runs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(runs) == 2
    assert sorted(int(field(r, "pass_no")) for r in runs) == [1, 2]