# hotdocs-criterion: sha256:3c10459bbb6111be39e394cf38aa42841a90076fc32c1221d3e9ecc406d600f3
import hashlib
import importlib.util
import json
import os
import re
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

CLAUDE_OUTPUT = {
    "type": "result",
    "is_error": False,
    "structured_output": {
        "facts": [
            {"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday",
             "quote": "ship Friday", "confidence": 0.9},
            {"kind": "entity", "entity_type": "risk", "entity_name": "x",
             "quote": "absent", "confidence": 0.9},
            {"kind": "entity", "entity_type": "risk", "entity_name": "y",
             "quote": "Friday", "confidence": 0.1},
        ]
    },
}


def _make_executable(path):
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_fake_claude(path):
    src = (
        "#!" + sys.executable + "\n"
        "import json\n"
        "import sys\n"
        "sys.stdout.write(" + repr(json.dumps(CLAUDE_OUTPUT)) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    _make_executable(path)


def _write_fake_dmt(path, log_path):
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    _make_executable(path)


def _duckdb_type(logical):
    t = logical.strip().lower()
    if t == "string" or t.startswith("string("):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    m = re.match(r"^decimal\((\d+)\s*,\s*(\d+)\)$", t)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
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
    if t == "json":
        return "VARCHAR"
    return "VARCHAR"


def _qi(name):
    return '"' + str(name).replace('"', '""') + '"'


def test_ac_build_007(tmp_path, monkeypatch, capsys):
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")

    # Workspace
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "extract_model = \"m\"\n"
        "\n"
        "[extract]\n"
        "passes = 2\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fakes
    claude = tmp_path / "fake_claude"
    _write_fake_claude(claude)
    dmt_log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt"
    _write_fake_dmt(dmt, dmt_log)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    # Build the conversation model ourselves to create the tables.
    base = gen / "conversation-pipeline"
    cp_path = base / "conversation_pipeline.py"
    if not cp_path.is_file():
        cp_path = base / "conversation_pipeline" / "__init__.py"
    conversation_pipeline = load_module(str(cp_path), "conversation_pipeline")

    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    fresh_ledger = tmp_path / "fixture_ledger"
    fresh_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=None,
        passes=2,
        ledger_dir=str(fresh_ledger),
        now="2026-01-01T00:00:00Z",
    )
    conv_model = field(conv, "model")

    import duckdb

    con = duckdb.connect(str(duckdb_path))
    try:
        for et in field(conv_model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(_qi(field(f, "name")) + " " + _duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _qi(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()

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
    runs = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(runs) == 2
    assert sorted(r["pass_no"] for r in runs) == [1, 2]