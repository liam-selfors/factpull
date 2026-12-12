# hotdocs-criterion: sha256:8cb84195ed9c8629fb5148eb7adcf1ebbd16431369da607da4811f78ad499b82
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


def write_executable(path, source):
    path.write_text(source, encoding="utf-8")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def duckdb_type(logical):
    t = logical.strip()
    low = t.lower()
    if low == "string" or low.startswith("string("):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low == "boolean":
        return "BOOLEAN"
    if low == "date":
        return "DATE"
    if low == "timestamp":
        return "TIMESTAMP"
    if low in ("float64",):
        return "DOUBLE"
    if low in ("float32",):
        return "REAL"
    return "VARCHAR"


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_007_conversation_counts_and_two_ledger_runs(tmp_path, monkeypatch, capsys):
    import duckdb

    # Workspace
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))
    db_path = tmp_path / "factpull.duckdb"
    toml_text = (
        "[sources]\n"
        + 'paths = ["sources"]\n'
        + "\n[model]\n"
        + 'provider = "anthropic"\n'
        + "\n[extract]\n"
        + "passes = 2\n"
        + "\n[output]\n"
        + 'target = "duckdb"\n'
        + "duckdb_path = " + json.dumps(str(db_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake claude
    claude = tmp_path / "fake_claude.py"
    write_executable(
        claude,
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "sys.stdout.write(" + repr(CLAUDE_OUTPUT) + ")\n"
        + "sys.stdout.flush()\n"
        + "sys.exit(0)\n",
    )
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt.py"
    write_executable(
        dmt,
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(str(dmt_log)) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n",
    )
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # Build the conversation model with the real conversation-pipeline
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "conversation-pipeline"
    cp_path = (
        base / "conversation_pipeline.py"
        if (base / "conversation_pipeline.py").is_file()
        else base / "conversation_pipeline" / "__init__.py"
    )
    conversation_pipeline = load_module(str(cp_path), "conversation_pipeline")

    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    pre_ledger = tmp_path / "pre_ledger"
    pre_ledger.mkdir()
    pre_cache = tmp_path / "pre_cache"
    pre_cache.mkdir()
    cb = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=str(pre_cache),
        passes=2,
        ledger_dir=str(pre_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(gen.parent),
    )
    conv_model = field(cb, "model")

    con = duckdb.connect(str(db_path))
    try:
        for et in field(conv_model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + quote_ident(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()

    build_task.main(["build", "--workspace", str(w)])

    out = capsys.readouterr().out
    lines = out.splitlines()
    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); "
        "1 fact(s) kept, 2 rejected (low_confidence 1, span_not_found 1)"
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
    assert sorted(field(r, "pass_no") for r in runs) == [1, 2]