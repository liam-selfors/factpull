# hotdocs-criterion: sha256:2a64af1b6d5e3437345dd61b0a488ad8f697ead23647cb9889564b3dd2b15fd2
import hashlib
import importlib.util
import json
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

FACT_1 = {
    "kind": "entity",
    "entity_type": "decision",
    "entity_name": "ship Friday",
    "quote": "ship Friday",
    "confidence": 0.9,
}
FACT_2 = {
    "kind": "entity",
    "entity_type": "risk",
    "entity_name": "yellow case",
    "quote": "the yellow case",
    "confidence": 0.9,
}


def _result(structured):
    return json.dumps({"type": "result", "is_error": False, "structured_output": structured})


def _make_executable(path):
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_claude_script(path, count_file, always_both):
    both = _result({"facts": [FACT_1, FACT_2]})
    one = _result({"facts": [FACT_1]})
    pairs = _result({"pairs": []})
    groups = _result({"groups": []})
    links = _result({"links": []})
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import sys\n"
        "import threading\n"
        "\n"
        "def _drain():\n"
        "    try:\n"
        "        sys.stdin.read()\n"
        "    except Exception:\n"
        "        pass\n"
        "\n"
        "_t = threading.Thread(target=_drain, daemon=True)\n"
        "_t.start()\n"
        "_t.join(2)\n"
        "\n"
        "BOTH = " + repr(both) + "\n"
        "ONE = " + repr(one) + "\n"
        "PAIRS = " + repr(pairs) + "\n"
        "GROUPS = " + repr(groups) + "\n"
        "LINKS = " + repr(links) + "\n"
        "COUNT_FILE = " + repr(str(count_file)) + "\n"
        "ALWAYS_BOTH = " + repr(bool(always_both)) + "\n"
        "\n"
        "args = sys.argv[1:]\n"
        "schema = ''\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a.split('=', 1)[1]\n"
        "\n"
        "if 'pairs' in schema:\n"
        "    out = PAIRS\n"
        "elif 'groups' in schema:\n"
        "    out = GROUPS\n"
        "elif 'links' in schema:\n"
        "    out = LINKS\n"
        "else:\n"
        "    n = 0\n"
        "    if os.path.exists(COUNT_FILE):\n"
        "        with open(COUNT_FILE) as f:\n"
        "            text = f.read().strip()\n"
        "        n = int(text) if text else 0\n"
        "    n += 1\n"
        "    with open(COUNT_FILE, 'w') as f:\n"
        "        f.write(str(n))\n"
        "    if ALWAYS_BOTH or n == 1:\n"
        "        out = BOTH\n"
        "    else:\n"
        "        out = ONE\n"
        "sys.stdout.write(out + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    Path(path).write_text(src, encoding="utf-8")
    _make_executable(path)


def write_fake_dmt(path, log_file, template):
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_file)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip()\n"
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] == \"'\":\n"
        "                    target = target[1:-1].replace(\"''\", \"'\")\n"
        "                elif len(target) >= 2 and target[0] == target[-1] and target[0] == '\"':\n"
        "                    target = target[1:-1]\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    Path(path).write_text(src, encoding="utf-8")
    _make_executable(path)


def duckdb_type(logical):
    t = logical.strip().lower()
    if t == "string" or t.startswith("string("):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    m = re.fullmatch(r"decimal\((\d+)\s*,\s*(\d+)\)", t)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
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
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    if t == "json":
        return "VARCHAR"
    return "VARCHAR"


def quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def find_gen():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def test_ac_build_008_unstable_discrepancy_reported_and_loaded(tmp_path, monkeypatch, capsys):
    gen = find_gen()
    tool_root = str(gen.parent)

    # Workspace with one conversation source.
    w = tmp_path / "ws"
    sources_dir = w / "sources"
    sources_dir.mkdir(parents=True)
    vtt = sources_dir / "standup.vtt"
    vtt.write_bytes(VTT_TEXT.encode("utf-8"))

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    duckdb_path = out_dir / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    # Template DuckDB: tables from the conversation model, built with the first call's facts.
    template_claude = tmp_path / "template_claude.py"
    write_claude_script(template_claude, tmp_path / "template_count.txt", always_both=True)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(template_claude))

    cp_base = gen / "conversation-pipeline"
    cp_path = cp_base / "conversation_pipeline.py"
    if not cp_path.is_file():
        cp_path = cp_base / "conversation_pipeline" / "__init__.py"
    conversation_pipeline = load_module(str(cp_path), "conversation_pipeline")

    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt.resolve()),
        content_hash=hashlib.sha256(vtt.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    template_ledger = tmp_path / "template_ledger"
    template_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(template_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=tool_root,
    )
    conv_model = field(conv, "model")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for et in field(conv_model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
        con.execute("CHECKPOINT")
    finally:
        con.close()

    # The build's model stand-in and fake dmt.
    claude = tmp_path / "claude.py"
    write_claude_script(claude, tmp_path / "extract_count.txt", always_both=False)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    dmt = tmp_path / "dmt"
    dmt_log = tmp_path / "dmt.log"
    write_fake_dmt(dmt, dmt_log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in captured.out.splitlines(), (
        "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )

    con = duckdb.connect(str(duckdb_path))
    try:
        rows = con.execute("SELECT entity_name FROM main.open_discrepancy").fetchall()
    finally:
        con.close()
    assert rows == [("yellow case",)]