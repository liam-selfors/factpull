# hotdocs-criterion: sha256:ffdbdc2f76c47e19fb2ec4c27a49f3ebbc39ec683ccee79e8ce265df22db7a30
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
import types as pytypes
from pathlib import Path

import duckdb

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


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    candidates = []
    local = Path(os.getcwd()) / "gen" / slug
    if local.is_dir():
        candidates.append(local)
    candidates.append(_gen_dir() / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return load_module(str(flat), module_name)
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return load_module(str(pkg), module_name)
    raise AssertionError("dependency not found: " + slug)


def _make_executable(path):
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_fake_claude(path):
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(CLAUDE_OUTPUT) + " + " + repr("\n") + ")\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    _make_executable(path)


def _write_fake_dmt(path, log_path):
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else " + repr("") + "\n"
        "with open(" + repr(str(log_path)) + ", " + repr("a") + ", encoding=" + repr("utf-8") + ") as fh:\n"
        "    fh.write(arg + " + repr("\n") + ")\n"
        "if arg == " + repr("test") + ":\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    _make_executable(path)


def _duckdb_type(logical):
    t = logical.strip().lower()
    m = re.fullmatch(r"decimal\((\d+)\s*,\s*(\d+)\)", t)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
    if t == "string" or t.startswith("string("):
        return "VARCHAR"
    mapping = {
        "bigint": "BIGINT",
        "timestamp_tz": "TIMESTAMPTZ",
        "integer": "INTEGER",
        "smallint": "SMALLINT",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "timestamp": "TIMESTAMP",
        "json": "VARCHAR",
        "float64": "DOUBLE",
        "float32": "REAL",
        "decimal": "DECIMAL(38,0)",
    }
    return mapping.get(t, "VARCHAR")


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_007_conversation_counts_and_two_ledger_runs(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    sources_dir = w / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"anthropic\"\n"
        "extract_model = \"m\"\n"
        "\n"
        "[extract]\n"
        "passes = 2\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    claude = tmp_path / "fake_claude"
    _write_fake_claude(claude)
    dmt_log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt"
    _write_fake_dmt(dmt, dmt_log)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    # Build the conversation model the same way the build will, to create its tables.
    conversation_pipeline = _load_dependency("conversation-pipeline")
    source = pytypes.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(VTT_TEXT.encode("utf-8")).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    fixture_ledger = tmp_path / "fixture-ledger"
    fixture_ledger.mkdir()
    fixture_cache = tmp_path / "fixture-cache"
    fixture_cache.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=str(fixture_cache),
        max_chars=6000,
        min_confidence=0.5,
        reserved=[],
        passes=2,
        ledger_dir=str(fixture_ledger),
        now="2026-01-01T00:00:00Z",
        tables=[],
    )
    conv_model = field(conv, "model")

    con = duckdb.connect(str(duckdb_path))
    try:
        for et in field(conv_model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote_ident(field(f, "name")) + " " + _duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote_ident(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()
    lines = captured.out.splitlines()

    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, 2 rejected "
        "(low_confidence 1, span_not_found 1)"
    ) in lines, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in lines, (
        "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), "stderr:\n" + captured.err
    runs = [
        json.loads(line)
        for line in runs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(runs) == 2
    assert sorted(int(field(r, "pass_no")) for r in runs) == [1, 2]