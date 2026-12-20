# hotdocs-criterion: sha256:db4b07d4bd205fe5ce8d0cb2de6525c556e3b44c50c2437363a2f4d00c5eb114
import hashlib
import importlib.util
import json
import os
import stat
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

import build_task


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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def dependency_path(slug):
    module_name = slug.replace("-", "_")
    local = Path(".").resolve() / "gen" / slug
    if local.is_dir():
        base = local
    else:
        gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
        base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def make_executable(path, source):
    path.write_text(source, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def duck_type(logical):
    t = logical.strip()
    if t == "string" or t.startswith("string("):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal("):
        return "DECIMAL" + t[len("decimal"):]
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
    return "VARCHAR"


def quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def test_ac_build_007_conversation_counts_and_two_ledger_runs(tmp_path, monkeypatch, capsys):
    # Workspace and source
    w = tmp_path / "ws"
    sources_dir = w / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_bytes = VTT_TEXT.encode("utf-8")
    vtt_path.write_bytes(vtt_bytes)

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"anthropic\"\n"
        + "extract_model = \"m\"\n"
        + "\n"
        + "[extract]\n"
        + "passes = 2\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake claude
    claude_script = tmp_path / "fake_claude.py"
    make_executable(
        claude_script,
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "sys.stdout.write(" + repr(CLAUDE_OUTPUT) + " + " + repr("\n") + ")\n"
        + "sys.stdout.flush()\n"
        + "sys.exit(0)\n",
    )
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude_script))

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    dmt_script = tmp_path / "fake_dmt.py"
    make_executable(
        dmt_script,
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else " + repr("") + "\n"
        + "with open(" + repr(str(dmt_log)) + ", " + repr("a") + ", encoding=" + repr("utf-8") + ") as f:\n"
        + "    f.write(arg + " + repr("\n") + ")\n"
        + "if arg == " + repr("test") + ":\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n",
    )
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))

    # Build the conversation model the same way, to create the tables
    cp = load_module(str(dependency_path("conversation-pipeline")), "conversation_pipeline")
    src = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path.resolve()),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    fixture_ledger = tmp_path / "fixture_ledger"
    fixture_ledger.mkdir()
    fixture_cache = tmp_path / "fixture_cache"
    fixture_cache.mkdir()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conv = cp.build_conversations(
        [src],
        model="m",
        cache_dir=str(fixture_cache),
        passes=2,
        ledger_dir=str(fixture_ledger),
        now=now,
        tables=[],
    )
    conv_model = field(conv, "model")

    import duckdb

    con = duckdb.connect(str(duckdb_path))
    try:
        for et in field(conv_model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()

    # When
    code = build_task.main(["build", "--workspace", str(w)])

    out = capsys.readouterr()
    lines = out.out.splitlines()

    expected_read = (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); "
        "1 fact(s) kept, 2 rejected (low_confidence 1, span_not_found 1)"
    )
    expected_disc = "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert expected_read in lines, (code, out.out, out.err)
    assert expected_disc in lines, (code, out.out, out.err)

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), (code, out.out, out.err)
    runs = [
        json.loads(line)
        for line in runs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(runs) == 2, runs
    assert sorted(field(r, "pass_no") for r in runs) == [1, 2], runs