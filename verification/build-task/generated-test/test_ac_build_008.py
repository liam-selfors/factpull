# hotdocs-criterion: sha256:f0ca46ce047cb4a8f57852224a715afea798e23078d754510cfa70904e4d921c
import hashlib
import importlib.util
import os
import stat
import sys
import types
from pathlib import Path

import duckdb

import build_task


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"

FACT_SHIP = (
    '{"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday", '
    '"quote": "ship Friday", "confidence": 0.9}'
)
FACT_YELLOW = (
    '{"kind": "entity", "entity_type": "risk", "entity_name": "yellow case", '
    '"quote": "the yellow case", "confidence": 0.9}'
)
FIRST_REPLY = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": ['
    + FACT_SHIP + ", " + FACT_YELLOW + "]}}"
)
LATER_REPLY = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": ['
    + FACT_SHIP + "]}}"
)
PAIRS_REPLY = '{"type": "result", "is_error": false, "structured_output": {"pairs": []}}'
GROUPS_REPLY = '{"type": "result", "is_error": false, "structured_output": {"groups": []}}'
LINKS_REPLY = '{"type": "result", "is_error": false, "structured_output": {"links": []}}'


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_fake_claude(path, counter_path):
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "schema = ''\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a.split('=', 1)[1]\n"
        "if 'pairs' in schema:\n"
        "    print(" + repr(PAIRS_REPLY) + ")\n"
        "elif 'groups' in schema:\n"
        "    print(" + repr(GROUPS_REPLY) + ")\n"
        "elif 'links' in schema:\n"
        "    print(" + repr(LINKS_REPLY) + ")\n"
        "else:\n"
        "    counter = " + repr(str(counter_path)) + "\n"
        "    try:\n"
        "        with open(counter, encoding='utf-8') as f:\n"
        "            n = int(f.read().strip() or '0')\n"
        "    except FileNotFoundError:\n"
        "        n = 0\n"
        "    n += 1\n"
        "    with open(counter, 'w', encoding='utf-8') as f:\n"
        "        f.write(str(n))\n"
        "    if n == 1:\n"
        "        print(" + repr(FIRST_REPLY) + ")\n"
        "    else:\n"
        "        print(" + repr(LATER_REPLY) + ")\n"
        "sys.exit(0)\n"
    )
    make_executable(path, src)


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
    make_executable(path, src)


def duck_type(logical):
    t = logical.strip()
    if t == "string" or t.startswith("string("):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t in ("float64", "double"):
        return "DOUBLE"
    if t == "float32":
        return "FLOAT"
    return "VARCHAR"


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_build_reports_unstable_discrepancy_and_loads_open_discrepancy(tmp_path, monkeypatch, capsys):
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    repo_root = str(gen.parent)

    # Workspace
    w = tmp_path / "ws"
    sources_dir = w / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))
    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = [" + repr("sources") + "]\n"
        "\n"
        "[model]\n"
        "provider = " + repr("anthropic") + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fakes
    counter_path = tmp_path / "extract_calls.txt"
    claude_path = tmp_path / "fake_claude"
    write_fake_claude(claude_path, counter_path)
    dmt_log = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    write_fake_dmt(dmt_path, dmt_log)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude_path))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    # Build the conversation model to create the tables, with the first call's facts
    cp_base = gen / "conversation-pipeline"
    cp_path = cp_base / "conversation_pipeline.py"
    if not cp_path.is_file():
        cp_path = cp_base / "conversation_pipeline" / "__init__.py"
    conversation_pipeline = load_module(str(cp_path), "conversation_pipeline")

    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    setup_ledger = tmp_path / "setup_ledger"
    setup_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(setup_ledger),
        now="2026-12-12T00:00:00Z",
        repo_root=repo_root,
    )
    model = field(conv, "model")
    entity_types = field(model, "entity_types")
    names = [field(e, "name") for e in entity_types]
    assert "open_discrepancy" in names

    con = duckdb.connect(str(duckdb_path))
    try:
        for entity in entity_types:
            cols = []
            for fld in field(entity, "fields"):
                cols.append(quote_ident(field(fld, "name")) + " " + duck_type(field(fld, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + quote_ident(field(entity, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    # Fresh extraction call count for the build itself
    if counter_path.exists():
        counter_path.unlink()
    capsys.readouterr()

    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in captured.out.splitlines(), captured.out

    con = duckdb.connect(str(duckdb_path))
    try:
        rows = con.execute('SELECT "entity_name" FROM main."open_discrepancy"').fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "yellow case"