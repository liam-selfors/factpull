# hotdocs-criterion: sha256:f94f395f1e1d894cb3c84ea3c3dbc7d7584bbb90e1fc0be051d9e6145fd65181
import hashlib
import importlib.util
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


def make_executable(path):
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_fake_claude(path, counter_path):
    src = (
        "#!" + sys.executable + "\n"
        "import json\n"
        "import os\n"
        "import sys\n"
        "COUNTER = " + repr(str(counter_path)) + "\n"
        "FIRST = " + repr([FACT_DECISION, FACT_RISK]) + "\n"
        "LATER = " + repr([FACT_DECISION]) + "\n"
        "args = sys.argv[1:]\n"
        "schema = ''\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a[len('--json-schema='):]\n"
        "def emit(out):\n"
        "    sys.stdout.write(json.dumps({'type': 'result', 'is_error': False, 'structured_output': out}))\n"
        "    sys.stdout.write('\\n')\n"
        "    sys.stdout.flush()\n"
        "if 'pairs' in schema:\n"
        "    emit({'pairs': []})\n"
        "elif 'groups' in schema:\n"
        "    emit({'groups': []})\n"
        "elif 'links' in schema:\n"
        "    emit({'links': []})\n"
        "else:\n"
        "    n = 0\n"
        "    if os.path.exists(COUNTER):\n"
        "        with open(COUNTER) as fh:\n"
        "            text = fh.read().strip()\n"
        "        n = int(text) if text else 0\n"
        "    n += 1\n"
        "    with open(COUNTER, 'w') as fh:\n"
        "        fh.write(str(n))\n"
        "    emit({'facts': FIRST if n == 1 else LATER})\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    make_executable(path)


def write_fake_dmt(path, log_path):
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "first = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as fh:\n"
        "    fh.write(first + '\\n')\n"
        "if first == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    make_executable(path)


def duck_type(logical):
    t = logical.strip()
    base = t.split("(")[0].strip()
    if base == "string":
        return "VARCHAR"
    if base == "bigint":
        return "BIGINT"
    if base == "decimal":
        return "DECIMAL" + t[len("decimal"):]
    if base == "timestamp_tz":
        return "TIMESTAMPTZ"
    if base == "timestamp":
        return "TIMESTAMP"
    if base == "integer":
        return "INTEGER"
    if base == "smallint":
        return "SMALLINT"
    if base == "boolean":
        return "BOOLEAN"
    if base == "date":
        return "DATE"
    if base in ("float64", "float32"):
        return "DOUBLE"
    return "VARCHAR"


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_008_unstable_discrepancy_reported_and_loaded(tmp_path, monkeypatch, capsys):
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    repo_root = gen.parent
    monkeypatch.chdir(repo_root)

    # Workspace
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [" + repr("sources") + "]\n"
        "\n"
        "[model]\n"
        "provider = " + repr("anthropic") + "\n"
        "extract_model = " + repr("m") + "\n"
        "\n"
        "[extract]\n"
        "passes = 2\n"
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

    # Build the conversation model to create the expected tables.
    base = gen / "conversation-pipeline"
    cp_path = base / "conversation_pipeline.py"
    if not cp_path.is_file():
        cp_path = base / "conversation_pipeline" / "__init__.py"
    conversation_pipeline = load_module(str(cp_path), "conversation_pipeline")

    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    test_ledger = tmp_path / "test-ledger"
    test_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(test_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(repo_root),
    )
    model = field(conv, "model")

    con = duckdb.connect(str(duckdb_path))
    try:
        for et in field(model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + quote_ident(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    # Reset the extraction counter so main's first extraction call is call 1.
    if counter_path.exists():
        counter_path.unlink()
    capsys.readouterr()

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    out = capsys.readouterr()

    assert rc == 0, out.err
    lines = out.out.splitlines()
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in lines, out.out

    con = duckdb.connect(str(duckdb_path))
    try:
        rows = con.execute('SELECT "entity_name" FROM main."open_discrepancy"').fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "yellow case"