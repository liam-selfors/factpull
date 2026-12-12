# hotdocs-criterion: sha256:f51d8d6681d690f0bdb61f9e57089fdda1cb1e4cfc9cc72ee8d76c4d7e78e7c8
import hashlib
import importlib.util
import os
import stat
import sys
import types
from datetime import datetime, timezone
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


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _make_executable(path):
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _duck_type(logical):
    t = logical.strip()
    base = t.split("(")[0].strip().lower()
    if base == "string":
        return "VARCHAR"
    if base == "bigint":
        return "BIGINT"
    if base == "decimal":
        return "DECIMAL" + t[len("decimal"):]
    if base == "timestamp_tz":
        return "TIMESTAMPTZ"
    if base == "integer":
        return "INTEGER"
    if base == "smallint":
        return "SMALLINT"
    if base == "boolean":
        return "BOOLEAN"
    if base == "date":
        return "DATE"
    if base == "timestamp":
        return "TIMESTAMP"
    if base == "float64":
        return "DOUBLE"
    if base == "float32":
        return "REAL"
    return "VARCHAR"


def _quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"


def _write_fake_claude(path, counter_path):
    first = {
        "type": "result",
        "is_error": False,
        "structured_output": {
            "facts": [
                {"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday",
                 "quote": "ship Friday", "confidence": 0.9},
                {"kind": "entity", "entity_type": "risk", "entity_name": "yellow case",
                 "quote": "the yellow case", "confidence": 0.9},
            ]
        },
    }
    later = {
        "type": "result",
        "is_error": False,
        "structured_output": {
            "facts": [
                {"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday",
                 "quote": "ship Friday", "confidence": 0.9},
            ]
        },
    }
    pairs = {"type": "result", "is_error": False, "structured_output": {"pairs": []}}
    groups = {"type": "result", "is_error": False, "structured_output": {"groups": []}}
    links = {"type": "result", "is_error": False, "structured_output": {"links": []}}
    src = (
        "#!" + sys.executable + "\n"
        "import json\n"
        "import os\n"
        "import sys\n"
        "COUNTER = " + repr(str(counter_path)) + "\n"
        "FIRST = " + repr(first) + "\n"
        "LATER = " + repr(later) + "\n"
        "PAIRS = " + repr(pairs) + "\n"
        "GROUPS = " + repr(groups) + "\n"
        "LINKS = " + repr(links) + "\n"
        "args = sys.argv[1:]\n"
        "schema = ''\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a[len('--json-schema='):]\n"
        "if 'pairs' in schema:\n"
        "    print(json.dumps(PAIRS))\n"
        "elif 'groups' in schema:\n"
        "    print(json.dumps(GROUPS))\n"
        "elif 'links' in schema:\n"
        "    print(json.dumps(LINKS))\n"
        "else:\n"
        "    n = 0\n"
        "    if os.path.exists(COUNTER):\n"
        "        with open(COUNTER, 'r', encoding='utf-8') as fh:\n"
        "            n = len([l for l in fh.read().splitlines() if l.strip()])\n"
        "    with open(COUNTER, 'a', encoding='utf-8') as fh:\n"
        "        fh.write('call\\n')\n"
        "    if n == 0:\n"
        "        print(json.dumps(FIRST))\n"
        "    else:\n"
        "        print(json.dumps(LATER))\n"
        "sys.exit(0)\n"
    )
    Path(path).write_text(src, encoding="utf-8")
    _make_executable(path)


def _write_fake_dmt(path, log_path):
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "first = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(first + '\\n')\n"
        "if first == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    Path(path).write_text(src, encoding="utf-8")
    _make_executable(path)


def test_ac_build_008_unstable_discrepancy_reported_and_loaded(tmp_path, monkeypatch, capsys):
    ws = tmp_path / "ws"
    sources_dir = ws / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[extract]\n"
        "passes = 2\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + '"' + str(duckdb_path).replace("\\", "\\\\").replace('"', '\\"') + '"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    counter_path = tmp_path / "claude_calls.txt"
    claude_path = tmp_path / "fake_claude"
    _write_fake_claude(claude_path, counter_path)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude_path))

    dmt_log = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    _write_fake_dmt(dmt_path, dmt_log)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Build the conversation model the way the criterion describes, to create the tables.
    gen = _gen_dir()
    repo_root = str(gen.parent)
    conversation_pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(VTT_TEXT.encode("utf-8")).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    fixture_ledger = tmp_path / "fixture-ledger"
    fixture_ledger.mkdir()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=None,
        max_chars=6000,
        min_confidence=0.5,
        passes=2,
        ledger_dir=str(fixture_ledger),
        now=now,
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")
    entity_types = field(conv_model, "entity_types")
    assert entity_types

    con = duckdb.connect(str(duckdb_path))
    try:
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote_ident(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote_ident(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    # Reset the extraction-call counter so the build's first extraction call gets both facts.
    if counter_path.exists():
        counter_path.unlink()
    capsys.readouterr()

    rc = build_task.main(["build", "--workspace", str(ws)])
    out = capsys.readouterr()

    assert rc == 0, out.err
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in out.out.splitlines(), out.out

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute("SELECT entity_name FROM main.open_discrepancy").fetchall()
    finally:
        con.close()
    assert len(rows) == 1, rows
    assert rows[0][0] == "yellow case"