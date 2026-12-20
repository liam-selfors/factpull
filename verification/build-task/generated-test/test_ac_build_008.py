# hotdocs-criterion: sha256:8f41c1fad38fd453f27081b73cdb91569f5c223ebcf6aa457c548c20a214841b
import hashlib
import importlib.util
import json
import os
import sys
import types
from pathlib import Path

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"

FACT_DECISION = {
    "kind": "entity",
    "entity_type": "decision",
    "entity_name": "ship Friday",
    "quote": "ship Friday",
    "confidence": 0.9,
}
FACT_RISK = {
    "kind": "entity",
    "entity_type": "risk",
    "entity_name": "yellow case",
    "quote": "the yellow case",
    "confidence": 0.9,
}


def result_line(structured):
    return json.dumps({"type": "result", "is_error": False, "structured_output": structured})


def write_executable(path, source):
    path.write_text(source, encoding="utf-8")
    os.chmod(str(path), 0o755)


def write_fake_claude(path, counter_path):
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "PAIRS = " + repr(result_line({"pairs": []})) + "\n"
        "GROUPS = " + repr(result_line({"groups": []})) + "\n"
        "LINKS = " + repr(result_line({"links": []})) + "\n"
        "FIRST = " + repr(result_line({"facts": [FACT_DECISION, FACT_RISK]})) + "\n"
        "LATER = " + repr(result_line({"facts": [FACT_DECISION]})) + "\n"
        "COUNTER = " + repr(str(counter_path)) + "\n"
        "args = sys.argv[1:]\n"
        "schema = ''\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a[len('--json-schema='):]\n"
        "if 'pairs' in schema:\n"
        "    out = PAIRS\n"
        "elif 'groups' in schema:\n"
        "    out = GROUPS\n"
        "elif 'links' in schema:\n"
        "    out = LINKS\n"
        "else:\n"
        "    try:\n"
        "        with open(COUNTER, encoding='utf-8') as f:\n"
        "            n = int(f.read().strip() or '0')\n"
        "    except FileNotFoundError:\n"
        "        n = 0\n"
        "    n += 1\n"
        "    with open(COUNTER, 'w', encoding='utf-8') as f:\n"
        "        f.write(str(n))\n"
        "    out = FIRST if n == 1 else LATER\n"
        "sys.stdout.write(out + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    write_executable(path, source)


def write_fake_dmt(path, log_path):
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    sys.stdout.write('Tests: 1 passed, 0 failed, 0 errored\\n')\n"
        "sys.exit(0)\n"
    )
    write_executable(path, source)


def duck_type(logical):
    t = logical.strip()
    low = t.lower()
    if low.startswith("string"):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "timestamp":
        return "TIMESTAMP"
    if low == "date":
        return "DATE"
    if low == "boolean":
        return "BOOLEAN"
    if low == "float64":
        return "DOUBLE"
    if low == "float32":
        return "REAL"
    return "VARCHAR"


def quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def load_conversation_pipeline():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "conversation-pipeline"
    flat = base / "conversation_pipeline.py"
    path = flat if flat.is_file() else base / "conversation_pipeline" / "__init__.py"
    return load_module(str(path), "conversation_pipeline"), gen.parent


def test_ac_build_008_unstable_discrepancy_reported_and_loaded(tmp_path, monkeypatch, capsys):
    # Workspace
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))
    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake claude
    counter_path = tmp_path / "claude_calls.txt"
    claude_path = tmp_path / "fake_claude"
    write_fake_claude(claude_path, counter_path)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude_path))

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    write_fake_dmt(dmt_path, dmt_log)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Build the conversation model for standup.vtt to create its tables.
    pipeline, tool_root = load_conversation_pipeline()
    content_hash = hashlib.sha256(vtt_path.read_bytes()).hexdigest()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=content_hash,
        media_type="text/vtt",
        meta={},
    )
    prep_ledger = tmp_path / "prep_ledger"
    prep_ledger.mkdir()
    prep_cache = tmp_path / "prep_cache"
    prep_cache.mkdir()
    conv = pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=str(prep_cache),
        passes=2,
        ledger_dir=str(prep_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(tool_root),
    )
    # Reset the extraction-call counter so the build's first call gets both facts.
    if counter_path.exists():
        counter_path.unlink()

    model = field(conv, "model")
    con = duckdb.connect(str(duckdb_path))
    try:
        for et in field(model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    lines = captured.out.splitlines()
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in lines, captured.out

    con = duckdb.connect(str(duckdb_path))
    try:
        rows = con.execute('SELECT "entity_name" FROM main."open_discrepancy"').fetchall()
    finally:
        con.close()
    assert len(rows) == 1, rows
    assert rows[0][0] == "yellow case"