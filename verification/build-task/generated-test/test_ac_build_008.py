# hotdocs-criterion: sha256:f0c409f5adba8334ddcf16da3d26b792e8b88ead6ad7dfc4c4701dd1ca1dd97e
import hashlib
import importlib.util
import json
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


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"

FACTS = [
    {"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday",
     "quote": "ship Friday", "confidence": 0.9},
    {"kind": "entity", "entity_type": "risk", "entity_name": "yellow case",
     "quote": "the yellow case", "confidence": 0.9},
]


def make_executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def claude_script(counter_path, always_first):
    return (
        "#!" + sys.executable + "\n"
        "import json\n"
        "import os\n"
        "import sys\n"
        "try:\n"
        "    if not sys.stdin.isatty():\n"
        "        sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
        "counter = " + repr(str(counter_path)) + "\n"
        "n = 0\n"
        "if os.path.exists(counter):\n"
        "    with open(counter) as fh:\n"
        "        text = fh.read().strip()\n"
        "    n = int(text) if text else 0\n"
        "n += 1\n"
        "with open(counter, 'w') as fh:\n"
        "    fh.write(str(n))\n"
        "facts = " + repr(FACTS) + "\n"
        "always_first = " + repr(always_first) + "\n"
        "if n > 1 and not always_first:\n"
        "    facts = facts[:1]\n"
        "print(json.dumps({'type': 'result', 'is_error': False, 'structured_output': {'facts': facts}}))\n"
        "sys.exit(0)\n"
    )


def dmt_script(log_path):
    return (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )


def duckdb_type(logical):
    t = logical.strip().lower()
    if t == "string" or t.startswith("string("):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return "DECIMAL" + logical.strip()[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t in ("integer", "smallint"):
        return "INTEGER"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t in ("float64", "float32", "double"):
        return "DOUBLE"
    return "VARCHAR"


def quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def test_ac_build_008_unstable_discrepancy_reported_and_loaded(tmp_path, monkeypatch, capsys):
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    tool_root = gen.parent

    # Workspace
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    vtt_path = ws / "sources" / "standup.vtt"
    vtt_path.write_text(VTT_TEXT, encoding="utf-8")
    duckdb_path = tmp_path / "fp.duckdb"
    (ws / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    make_executable(dmt_path, dmt_script(dmt_log))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Prepare tables from the conversation model built with the first call's facts
    prep_claude = tmp_path / "prep_claude"
    make_executable(prep_claude, claude_script(tmp_path / "prep_counter.txt", True))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(prep_claude))

    cp_dir = gen / "conversation-pipeline"
    cp_path = cp_dir / "conversation_pipeline.py"
    if not cp_path.is_file():
        cp_path = cp_dir / "conversation_pipeline" / "__init__.py"
    conversation_pipeline = load_module(str(cp_path), "conversation_pipeline")

    data = vtt_path.read_bytes()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    prep_ledger = tmp_path / "prep_ledger"
    prep_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(prep_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(tool_root),
    )
    conv_model = field(conv, "model")
    entity_types = field(conv_model, "entity_types")
    names = [field(e, "name") for e in entity_types]
    assert "open_discrepancy" in names

    con = duckdb.connect(str(duckdb_path))
    try:
        for entity in entity_types:
            cols = []
            for f in field(entity, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + quote_ident(field(entity, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    # The counting stand-in for the main build
    counting_claude = tmp_path / "counting_claude"
    counter = tmp_path / "counter.txt"
    make_executable(counting_claude, claude_script(counter, False))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(counting_claude))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(ws)])
    captured = capsys.readouterr()

    assert rc == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    lines = captured.out.splitlines()
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in lines, captured.out

    con = duckdb.connect(str(duckdb_path))
    try:
        rows = con.execute('SELECT "entity_name" FROM main."open_discrepancy"').fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "yellow case"