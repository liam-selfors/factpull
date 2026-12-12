# hotdocs-criterion: sha256:819f1fb5ed795ce887f227ff12b25d409e58d86fa23272604852a83c4ec6c3c6
import hashlib
import importlib.util
import os
import re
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


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"

PAIRS_OUT = '{"type": "result", "is_error": false, "structured_output": {"pairs": []}}'
GROUPS_OUT = '{"type": "result", "is_error": false, "structured_output": {"groups": []}}'
LINKS_OUT = '{"type": "result", "is_error": false, "structured_output": {"links": []}}'
FIRST_OUT = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": ['
    '{"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday", '
    '"quote": "ship Friday", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "yellow case", '
    '"quote": "the yellow case", "confidence": 0.9}]}}'
)
LATER_OUT = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": ['
    '{"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday", '
    '"quote": "ship Friday", "confidence": 0.9}]}}'
)


def make_executable(path):
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_claude_script(path, counter_path):
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "schema = ''\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a[len('--json-schema='):]\n"
        "if 'pairs' in schema:\n"
        "    sys.stdout.write(" + repr(PAIRS_OUT) + " + '\\n')\n"
        "elif 'groups' in schema:\n"
        "    sys.stdout.write(" + repr(GROUPS_OUT) + " + '\\n')\n"
        "elif 'links' in schema:\n"
        "    sys.stdout.write(" + repr(LINKS_OUT) + " + '\\n')\n"
        "else:\n"
        "    with open(" + repr(str(counter_path)) + ", 'a', encoding='utf-8') as f:\n"
        "        f.write('call\\n')\n"
        "    with open(" + repr(str(counter_path)) + ", 'r', encoding='utf-8') as f:\n"
        "        n = len([l for l in f.read().splitlines() if l.strip()])\n"
        "    if n == 1:\n"
        "        sys.stdout.write(" + repr(FIRST_OUT) + " + '\\n')\n"
        "    else:\n"
        "        sys.stdout.write(" + repr(LATER_OUT) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    Path(path).write_text(src, encoding="utf-8")
    make_executable(path)


def write_fake_dmt(path, log_path):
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
    Path(path).write_text(src, encoding="utf-8")
    make_executable(path)


def duckdb_type(logical):
    t = logical.strip()
    low = t.lower()
    if low == "string" or low.startswith("string("):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    m = re.match(r"^decimal\((\d+)\s*,\s*(\d+)\)$", low)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low == "boolean":
        return "BOOLEAN"
    if low in ("float64", "float32"):
        return "DOUBLE"
    if low == "date":
        return "DATE"
    if low == "timestamp":
        return "TIMESTAMP"
    return "VARCHAR"


def load_conversation_pipeline():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "conversation-pipeline"
    path = base / "conversation_pipeline.py"
    if not path.is_file():
        path = base / "conversation_pipeline" / "__init__.py"
    return load_module(str(path), "conversation_pipeline")


def test_ac_build_008_unstable_discrepancy_reported_and_loaded(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources_dir = workspace / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    write_fake_dmt(dmt_path, dmt_log)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Fixture model: built with its own script and counter, so it sees the
    # first call's facts in pass 1 exactly as the build will.
    fixture_counter = tmp_path / "fixture_calls.txt"
    fixture_claude = tmp_path / "fixture_claude"
    write_claude_script(fixture_claude, fixture_counter)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(fixture_claude))

    cp = load_conversation_pipeline()
    content_hash = hashlib.sha256(vtt_path.read_bytes()).hexdigest()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=content_hash,
        media_type="text/vtt",
        meta={},
    )
    fixture_ledger = tmp_path / "fixture_ledger"
    fixture_ledger.mkdir()
    conv = cp.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(fixture_ledger),
        now="2026-01-01T00:00:00Z",
    )
    conv_model = field(conv, "model")
    entity_types = field(conv_model, "entity_types")
    assert entity_types, "conversation model names no tables"

    con = duckdb.connect(str(duckdb_path))
    try:
        for et in entity_types:
            name = field(et, "name")
            cols = []
            for fd in field(et, "fields"):
                cols.append('"' + field(fd, "name") + '" ' + duckdb_type(field(fd, "type")))
            con.execute('CREATE TABLE IF NOT EXISTS main."' + name + '" (' + ", ".join(cols) + ")")
    finally:
        con.close()

    # The build's own model script with a fresh counter.
    build_counter = tmp_path / "build_calls.txt"
    build_claude = tmp_path / "build_claude"
    write_claude_script(build_claude, build_counter)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(build_claude))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(workspace)])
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
    assert len(rows) == 1, rows
    assert rows[0][0] == "yellow case"