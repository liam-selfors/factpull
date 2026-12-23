# hotdocs-criterion: sha256:0530f900a3ec7e2318c2ffb4daa6466aa4f063c20487a2f324f4c8c58a5c2018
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


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"

PAIRS_OUT = '{"type": "result", "is_error": false, "structured_output": {"pairs": []}}'
GROUPS_OUT = '{"type": "result", "is_error": false, "structured_output": {"groups": []}}'
LINKS_OUT = '{"type": "result", "is_error": false, "structured_output": {"links": []}}'
FIRST_OUT = (
    '{"type": "result", "is_error": false, '
    '"structured_output": {"facts": [{"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday", "quote": "ship Friday", '
    '"confidence": 0.9}, {"kind": "entity", "entity_type": "risk", "entity_name": "yellow case", "quote": "the yellow case", '
    '"confidence": 0.9}]}}'
)
LATER_OUT = (
    '{"type": "result", "is_error": false, '
    '"structured_output": {"facts": [{"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday", "quote": "ship Friday", '
    '"confidence": 0.9}]}}'
)


def make_executable(path, text):
    Path(path).write_text(text, encoding="utf-8")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_fake_claude(path, counter_path):
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "schema = ''\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a[len('--json-schema='):]\n"
        "COUNTER = " + repr(str(counter_path)) + "\n"
        "if 'pairs' in schema:\n"
        "    sys.stdout.write(" + repr(PAIRS_OUT) + " + '\\n')\n"
        "elif 'groups' in schema:\n"
        "    sys.stdout.write(" + repr(GROUPS_OUT) + " + '\\n')\n"
        "elif 'links' in schema:\n"
        "    sys.stdout.write(" + repr(LINKS_OUT) + " + '\\n')\n"
        "else:\n"
        "    n = 0\n"
        "    if os.path.exists(COUNTER):\n"
        "        with open(COUNTER, encoding='utf-8') as f:\n"
        "            t = f.read().strip()\n"
        "        n = int(t) if t else 0\n"
        "    n += 1\n"
        "    with open(COUNTER, 'w', encoding='utf-8') as f:\n"
        "        f.write(str(n))\n"
        "    if n == 1:\n"
        "        sys.stdout.write(" + repr(FIRST_OUT) + " + '\\n')\n"
        "    else:\n"
        "        sys.stdout.write(" + repr(LATER_OUT) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    make_executable(path, src)


def write_fake_dmt(path, log_path, template_path):
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "first = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(first + '\\n')\n"
        "if first == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if first == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    make_executable(path, src)


def duck_type(logical):
    t = logical.strip()
    low = t.lower()
    if low.startswith("string"):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low == "boolean":
        return "BOOLEAN"
    if low == "date":
        return "DATE"
    if low == "timestamp":
        return "TIMESTAMP"
    if low == "float64":
        return "DOUBLE"
    if low == "float32":
        return "FLOAT"
    return "VARCHAR"


def qi(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_008(tmp_path, monkeypatch, capsys):
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    tool_root = gen.parent

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(VTT.encode("utf-8"))
    duckdb_path = tmp_path / "factpull.duckdb"
    (w / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    counter = tmp_path / "claude_count.txt"
    claude = tmp_path / "fake_claude"
    write_fake_claude(claude, counter)
    dmt_log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    dmt = tmp_path / "fake_dmt"
    write_fake_dmt(dmt, dmt_log, template)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    # Build the conversation model the test creates tables from.
    base = gen / "conversation-pipeline"
    cp_path = base / "conversation_pipeline.py"
    if not cp_path.is_file():
        cp_path = base / "conversation_pipeline" / "__init__.py"
    conversation_pipeline = load_module(str(cp_path), "conversation_pipeline")

    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(VTT.encode("utf-8")).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    model_ledger = tmp_path / "model_ledger"
    model_ledger.mkdir()
    model_cache = tmp_path / "model_cache"
    model_cache.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=str(model_cache),
        passes=2,
        ledger_dir=str(model_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(tool_root),
    )
    conv_model = field(conv, "model")
    entity_types = field(conv_model, "entity_types")
    assert any(field(e, "name") == "open_discrepancy" for e in entity_types)

    con = duckdb.connect(str(template))
    try:
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(qi(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute("CREATE TABLE main." + qi(field(et, "name")) + " (" + ", ".join(cols) + ")")
    finally:
        con.close()

    # Reset the extraction counter so the build's first extraction call is "the first one".
    if counter.exists():
        counter.unlink()

    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in out.splitlines()

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute("SELECT entity_name FROM main.open_discrepancy").fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "yellow case"