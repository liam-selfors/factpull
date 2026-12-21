# hotdocs-criterion: sha256:4baa1be9fb6cfae475dfd81c797b5ecea35a47cebb6ff1a43eea1ba34ebf99d4
import hashlib
import importlib.util
import json
import os
import stat
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

import duckdb

import build_task


VTT_TEXT = (
    "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n"
    "<v Ada>We ship Friday. Risk: the yellow case.\n"
)

PAIRS_REPLY = '{"type": "result", "is_error": false, "structured_output": {"pairs": []}}'
GROUPS_REPLY = '{"type": "result", "is_error": false, "structured_output": {"groups": []}}'
LINKS_REPLY = '{"type": "result", "is_error": false, "structured_output": {"links": []}}'
FIRST_REPLY = (
    '{"type": "result", "is_error": false, '
    '"structured_output": {"facts": [{"kind": "entity", "entity_type": "decision", '
    '"entity_name": "ship Friday", "quote": "ship Friday", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "yellow case", '
    '"quote": "the yellow case", "confidence": 0.9}]}}'
)
LATER_REPLY = (
    '{"type": "result", "is_error": false, '
    '"structured_output": {"facts": [{"kind": "entity", "entity_type": "decision", '
    '"entity_name": "ship Friday", "quote": "ship Friday", "confidence": 0.9}]}}'
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def make_executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_fake_claude(path, counter_path, always_first):
    lines = [
        "#!" + sys.executable,
        "import sys",
        "COUNTER = " + repr(str(counter_path)),
        "PAIRS = " + repr(PAIRS_REPLY),
        "GROUPS = " + repr(GROUPS_REPLY),
        "LINKS = " + repr(LINKS_REPLY),
        "FIRST = " + repr(FIRST_REPLY),
        "LATER = " + repr(LATER_REPLY),
        "ALWAYS_FIRST = " + repr(bool(always_first)),
        "args = sys.argv[1:]",
        "schema = ''",
        "for i, a in enumerate(args):",
        "    if a == '--json-schema' and i + 1 < len(args):",
        "        schema = args[i + 1]",
        "    elif a.startswith('--json-schema='):",
        "        schema = a[len('--json-schema='):]",
        "if 'pairs' in schema:",
        "    sys.stdout.write(PAIRS + '\\n')",
        "elif 'groups' in schema:",
        "    sys.stdout.write(GROUPS + '\\n')",
        "elif 'links' in schema:",
        "    sys.stdout.write(LINKS + '\\n')",
        "else:",
        "    n = 0",
        "    try:",
        "        with open(COUNTER, 'r', encoding='utf-8') as fh:",
        "            n = len([x for x in fh.read().splitlines() if x.strip()])",
        "    except OSError:",
        "        n = 0",
        "    n += 1",
        "    with open(COUNTER, 'a', encoding='utf-8') as fh:",
        "        fh.write('call\\n')",
        "    sys.stdout.write((FIRST if (ALWAYS_FIRST or n == 1) else LATER) + '\\n')",
        "sys.stdout.flush()",
        "sys.exit(0)",
        "",
    ]
    make_executable(path, "\n".join(lines))


def write_fake_dmt(path, log_path):
    lines = [
        "#!" + sys.executable,
        "import sys",
        "LOG = " + repr(str(log_path)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as fh:",
        "    fh.write(arg + '\\n')",
        "if arg == 'test':",
        "    sys.stdout.write('Tests: 1 passed, 0 failed, 0 errored\\n')",
        "sys.exit(0)",
        "",
    ]
    make_executable(path, "\n".join(lines))


def duck_type(logical):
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
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t in ("float64", "float32", "double"):
        return "DOUBLE"
    return "VARCHAR"


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_008_unstable_discrepancy_reported_and_loaded(tmp_path, monkeypatch, capsys):
    gen = gen_dir()
    repo_root = str(gen.parent)

    # Workspace
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[extract]\n"
        "passes = 2\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    write_fake_dmt(dmt_path, dmt_log)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    # Fixture: build the conversation model with the first call's facts
    fixture_claude = tmp_path / "fixture_claude"
    write_fake_claude(fixture_claude, tmp_path / "fixture_counter.log", always_first=True)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(fixture_claude))

    pipeline_path = gen / "conversation-pipeline" / "conversation_pipeline.py"
    if not pipeline_path.is_file():
        pipeline_path = gen / "conversation-pipeline" / "conversation_pipeline" / "__init__.py"
    pipeline = load_module(str(pipeline_path), "conversation_pipeline")

    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    fixture_ledger = tmp_path / "fixture_ledger"
    fixture_ledger.mkdir()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conv = pipeline.build_conversations(
        [source],
        model="m",
        max_chars=6000,
        min_confidence=0.5,
        reserved=[],
        passes=2,
        ledger_dir=str(fixture_ledger),
        now=now,
        tables=[],
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")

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

    # The build itself uses the counting fake
    build_claude = tmp_path / "build_claude"
    write_fake_claude(build_claude, tmp_path / "build_counter.log", always_first=False)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(build_claude))
    capsys.readouterr()

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert rc == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in captured.out.splitlines(), (
        "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )

    con = duckdb.connect(str(duckdb_path))
    try:
        rows = con.execute('SELECT "entity_name" FROM main."open_discrepancy"').fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "yellow case"