# hotdocs-criterion: sha256:77fd4a4df457fe91a3f58c33f54333d927acd5ce5f4d469ef582d4b61cfea4b7
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
import types
from datetime import datetime, timezone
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


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"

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


def _make_executable(path):
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_claude(path, counter_path, always_both):
    src = (
        "#!" + sys.executable + "\n"
        "import json\n"
        "import sys\n"
        "FACTS = " + repr([FACT_DECISION, FACT_RISK]) + "\n"
        "COUNTER = " + repr(str(counter_path)) + "\n"
        "ALWAYS_BOTH = " + repr(always_both) + "\n"
        "args = sys.argv[1:]\n"
        "schema = ''\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a[len('--json-schema='):]\n"
        "if 'pairs' in schema:\n"
        "    out = {'pairs': []}\n"
        "elif 'groups' in schema:\n"
        "    out = {'groups': []}\n"
        "elif 'links' in schema:\n"
        "    out = {'links': []}\n"
        "else:\n"
        "    try:\n"
        "        with open(COUNTER, 'r', encoding='utf-8') as fh:\n"
        "            n = int(fh.read().strip() or '0')\n"
        "    except FileNotFoundError:\n"
        "        n = 0\n"
        "    n += 1\n"
        "    with open(COUNTER, 'w', encoding='utf-8') as fh:\n"
        "        fh.write(str(n))\n"
        "    if ALWAYS_BOTH or n == 1:\n"
        "        out = {'facts': FACTS}\n"
        "    else:\n"
        "        out = {'facts': FACTS[:1]}\n"
        "sys.stdout.write(json.dumps({'type': 'result', 'is_error': False, 'structured_output': out}) + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    _make_executable(path)


def _write_dmt(path, log_path):
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "first = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(first + '\\n')\n"
        "if first == 'test':\n"
        "    sys.stdout.write('Tests: 1 passed, 0 failed, 0 errored\\n')\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    _make_executable(path)


def _duck_type(logical):
    t = logical.strip()
    if t == "string" or re.fullmatch(r"string\(\d+\)", t):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    m = re.fullmatch(r"decimal\((\d+),\s*(\d+)\)", t)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    fallback = {
        "integer": "INTEGER",
        "smallint": "SMALLINT",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "timestamp": "TIMESTAMP",
        "float64": "DOUBLE",
        "float32": "REAL",
        "json": "VARCHAR",
    }
    return fallback.get(t, "VARCHAR")


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_008_unstable_discrepancy_reported_and_loaded(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources_dir = workspace / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_path.write_bytes(VTT.encode("utf-8"))

    duckdb_path = tmp_path / "fp.duckdb"
    toml = (
        "[model]\n"
        "provider = " + json.dumps("anthropic") + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path.as_posix()) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    dmt_log = tmp_path / "dmt.log"
    dmt_script = tmp_path / "fake_dmt"
    _write_dmt(dmt_script, dmt_log)

    pre_claude = tmp_path / "fake_claude_pre"
    _write_claude(pre_claude, tmp_path / "pre_counter.txt", True)
    build_claude = tmp_path / "fake_claude_build"
    _write_claude(build_claude, tmp_path / "build_counter.txt", False)

    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("FACTPULL_CLAUDE", str(pre_claude))

    # Build the conversation model the way the pipeline does, to create its tables.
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
        content_hash=hashlib.sha256(VTT.encode("utf-8")).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    pre_ledger = tmp_path / "pre_ledger"
    pre_ledger.mkdir()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(pre_ledger),
        now=now,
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
                cols.append(_quote_ident(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote_ident(field(entity, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    monkeypatch.setenv("FACTPULL_CLAUDE", str(build_claude))
    capsys.readouterr()

    rc = build_task.main(["build", "--workspace", str(workspace)])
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