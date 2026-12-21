# hotdocs-criterion: sha256:8f2f71e6e851bc19f313f8afa4280293deebb0db07ea4a0de074de78a9e3105f
import hashlib
import importlib.util
import os
import sys
import types
from pathlib import Path

import duckdb

import build_task


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"

FACTS = [
    {"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday",
     "quote": "ship Friday", "confidence": 0.9},
    {"kind": "entity", "entity_type": "risk", "entity_name": "yellow case",
     "quote": "the yellow case", "confidence": 0.9},
]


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
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    return load_module(str(path), module_name)


def _write_claude_script(path, count_path):
    src = (
        "#!" + sys.executable + "\n"
        + "import json\n"
        + "import os\n"
        + "import sys\n"
        + "COUNT = " + repr(str(count_path)) + "\n"
        + "FACTS = " + repr(FACTS) + "\n"
        + "args = sys.argv[1:]\n"
        + "schema = ''\n"
        + "for i, a in enumerate(args):\n"
        + "    if a == '--json-schema' and i + 1 < len(args):\n"
        + "        schema = args[i + 1]\n"
        + "    elif a.startswith('--json-schema='):\n"
        + "        schema = a[len('--json-schema='):]\n"
        + "def emit(out):\n"
        + "    sys.stdout.write(json.dumps({'type': 'result', 'is_error': False, 'structured_output': out}))\n"
        + "    sys.stdout.write('\\n')\n"
        + "    sys.stdout.flush()\n"
        + "if 'pairs' in schema:\n"
        + "    emit({'pairs': []})\n"
        + "elif 'groups' in schema:\n"
        + "    emit({'groups': []})\n"
        + "elif 'links' in schema:\n"
        + "    emit({'links': []})\n"
        + "else:\n"
        + "    n = 0\n"
        + "    if os.path.exists(COUNT):\n"
        + "        with open(COUNT) as f:\n"
        + "            text = f.read().strip()\n"
        + "        n = int(text) if text else 0\n"
        + "    n += 1\n"
        + "    with open(COUNT, 'w') as f:\n"
        + "        f.write(str(n))\n"
        + "    facts = FACTS if n == 1 else FACTS[:1]\n"
        + "    emit({'facts': facts})\n"
        + "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    os.chmod(str(path), 0o755)


def _write_fake_dmt(path, log_path):
    src = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "LOG = " + repr(str(log_path)) + "\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    os.chmod(str(path), 0o755)


def _duck_type(logical):
    t = logical.strip()
    if t == "string" or t.startswith("string("):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    other = {
        "integer": "INTEGER",
        "smallint": "SMALLINT",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "timestamp": "TIMESTAMP",
        "float64": "DOUBLE",
        "float32": "REAL",
        "json": "VARCHAR",
    }
    return other.get(t, "VARCHAR")


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_008_unstable_discrepancy_open(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources_dir = workspace / "sources"
    sources_dir.mkdir(parents=True)
    vtt_bytes = VTT_TEXT.encode("utf-8")
    vtt_path = sources_dir / "standup.vtt"
    vtt_path.write_bytes(vtt_bytes)

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        + "paths = [" + repr("sources") + "]\n"
        + "\n"
        + "[model]\n"
        + "provider = " + repr("anthropic") + "\n"
        + "extract_model = " + repr("m") + "\n"
        + "\n"
        + "[extract]\n"
        + "passes = 2\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    count_path = tmp_path / "extract_count.txt"
    claude_path = tmp_path / "fake_claude.py"
    _write_claude_script(claude_path, count_path)

    dmt_log = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt.py"
    _write_fake_dmt(dmt_path, dmt_log)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude_path))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    # Build the conversation model the test uses to create the tables.
    repo_root = str(_gen_dir().parent)
    conversation_pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    prep_ledger = tmp_path / "prep-ledger"
    prep_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=None,
        passes=2,
        ledger_dir=str(prep_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=repo_root,
    )
    model = field(conv, "model")

    # Reset the extraction counter so the build's first call is the first one.
    if count_path.exists():
        count_path.unlink()

    con = duckdb.connect(str(duckdb_path))
    try:
        for et in field(model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote_ident(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote_ident(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert rc == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    lines = captured.out.splitlines()
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in lines, captured.out

    con = duckdb.connect(str(duckdb_path))
    try:
        rows = con.execute('SELECT "entity_name" FROM main."open_discrepancy"').fetchall()
    finally:
        con.close()
    assert rows == [("yellow case",)]