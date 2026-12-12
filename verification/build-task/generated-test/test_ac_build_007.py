# hotdocs-criterion: sha256:b153b6642bde4dbb1721e46e70b31c415bb1916fe5b822ab602a7b8644f47a45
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


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"

CLAUDE_OUTPUT = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": [{"kind": "entity", "entity_type": "decision", '
    '"entity_name": "ship Friday", "quote": "ship Friday", "confidence": 0.9}, {"kind": "entity", "entity_type": "risk", '
    '"entity_name": "x", "quote": "absent", "confidence": 0.9}, {"kind": "entity", "entity_type": "risk", "entity_name": "y", '
    '"quote": "Friday", "confidence": 0.1}]}}'
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _make_executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_fake_claude(path):
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "try:\n"
        "    if not sys.stdin.isatty():\n"
        "        sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
        "sys.stdout.write(" + repr(CLAUDE_OUTPUT) + " + '\\n')\n"
        "sys.exit(0)\n"
    )
    _make_executable(path, src)


def _write_fake_dmt(path, log_path):
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    _make_executable(path, src)


def _duckdb_type(logical):
    t = logical.strip()
    if t == "string" or t.startswith("string("):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    m = re.fullmatch(r"decimal\((\d+)\s*,\s*(\d+)\)", t)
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
    return "VARCHAR"


def test_ac_build_007_conversation_counts_and_two_ledger_runs(tmp_path, monkeypatch, capsys):
    import duckdb

    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    tool_root = gen.parent

    # Workspace
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    vtt = w / "sources" / "standup.vtt"
    vtt.write_bytes(VTT_TEXT.encode("utf-8"))
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = ['sources']\n"
        "\n"
        "[model]\n"
        "provider = 'anthropic'\n"
        "\n"
        "[extract]\n"
        "passes = 2\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fakes
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    claude = bin_dir / "fake_claude"
    _write_fake_claude(claude)
    dmt_log = tmp_path / "dmt.log"
    dmt = bin_dir / "fake_dmt"
    _write_fake_dmt(dmt, dmt_log)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    # Build the conversation model ourselves to create the tables
    cp_path = gen / "conversation-pipeline" / "conversation_pipeline.py"
    if not cp_path.is_file():
        cp_path = gen / "conversation-pipeline" / "conversation_pipeline" / "__init__.py"
    cp = load_module(str(cp_path), "conversation_pipeline")

    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt.resolve()),
        content_hash=hashlib.sha256(VTT_TEXT.encode("utf-8")).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    side_ledger = tmp_path / "side-ledger"
    side_ledger.mkdir()
    conv = cp.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(side_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(tool_root),
    )
    conv_model = field(conv, "model")
    entity_types = field(conv_model, "entity_types")
    assert entity_types, "conversation model names no tables"

    con = duckdb.connect(str(duckdb_path))
    try:
        for et in entity_types:
            cols = []
            for fl in field(et, "fields"):
                cols.append('"' + field(fl, "name") + '" ' + _duckdb_type(field(fl, "type")))
            con.execute('CREATE TABLE main."' + field(et, "name") + '" (' + ", ".join(cols) + ")")
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    lines = out.splitlines()

    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, 2 rejected "
        "(low_confidence 1, span_not_found 1)"
    ) in lines, "rc=" + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in lines, (
        "rc=" + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err
    )

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), "missing " + str(runs_path) + "\nstderr:\n" + err
    runs = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(runs) == 2, runs
    assert sorted(r["pass_no"] for r in runs) == [1, 2], runs