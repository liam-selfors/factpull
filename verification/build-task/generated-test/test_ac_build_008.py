# hotdocs-criterion: sha256:1f08b587308cad76de7e0cb7c602af5531a3b4bd374a646d534b80c22e2ab903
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


def _write_fake_claude(path, counter_path):
    src = ""
    src += "#!" + sys.executable + "\n"
    src += "import json\n"
    src += "import os\n"
    src += "import sys\n"
    src += "import threading\n"
    src += "def _drain():\n"
    src += "    try:\n"
    src += "        sys.stdin.read()\n"
    src += "    except Exception:\n"
    src += "        pass\n"
    src += "_t = threading.Thread(target=_drain, daemon=True)\n"
    src += "_t.start()\n"
    src += "_t.join(5)\n"
    src += "COUNTER = " + repr(str(counter_path)) + "\n"
    src += "FACT_DECISION = " + repr(FACT_DECISION) + "\n"
    src += "FACT_RISK = " + repr(FACT_RISK) + "\n"
    src += "args = sys.argv[1:]\n"
    src += "schema = ''\n"
    src += "for i, a in enumerate(args):\n"
    src += "    if a == '--json-schema' and i + 1 < len(args):\n"
    src += "        schema = args[i + 1]\n"
    src += "    elif a.startswith('--json-schema='):\n"
    src += "        schema = a[len('--json-schema='):]\n"
    src += "def out(so):\n"
    src += "    sys.stdout.write(json.dumps({'type': 'result', 'is_error': False, 'structured_output': so}) + '\\n')\n"
    src += "    sys.stdout.flush()\n"
    src += "    os._exit(0)\n"
    src += "if 'pairs' in schema:\n"
    src += "    out({'pairs': []})\n"
    src += "if 'groups' in schema:\n"
    src += "    out({'groups': []})\n"
    src += "if 'links' in schema:\n"
    src += "    out({'links': []})\n"
    src += "n = 0\n"
    src += "if os.path.exists(COUNTER):\n"
    src += "    with open(COUNTER) as fh:\n"
    src += "        text = fh.read().strip()\n"
    src += "    n = int(text) if text else 0\n"
    src += "n += 1\n"
    src += "with open(COUNTER, 'w') as fh:\n"
    src += "    fh.write(str(n))\n"
    src += "if n == 1:\n"
    src += "    out({'facts': [FACT_DECISION, FACT_RISK]})\n"
    src += "out({'facts': [FACT_DECISION]})\n"
    path.write_text(src, encoding="utf-8")
    _make_executable(path)


def _write_fake_dmt(path, log_path, template_path):
    src = ""
    src += "#!" + sys.executable + "\n"
    src += "import os\n"
    src += "import shutil\n"
    src += "import sys\n"
    src += "LOG = " + repr(str(log_path)) + "\n"
    src += "TEMPLATE = " + repr(str(template_path)) + "\n"
    src += "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    src += "with open(LOG, 'a') as fh:\n"
    src += "    fh.write(cmd + '\\n')\n"
    src += "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
    src += "    target = None\n"
    src += "    with open('profiles.yml', encoding='utf-8') as fh:\n"
    src += "        for line in fh:\n"
    src += "            s = line.strip()\n"
    src += "            if s.startswith('path:'):\n"
    src += "                v = s[len('path:'):].strip()\n"
    src += "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
    src += "                    v = v[1:-1]\n"
    src += "                target = v\n"
    src += "                break\n"
    src += "    if target:\n"
    src += "        shutil.copyfile(TEMPLATE, target)\n"
    src += "if cmd == 'test':\n"
    src += "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    src += "sys.exit(0)\n"
    path.write_text(src, encoding="utf-8")
    _make_executable(path)


def _duck_type(logical):
    t = str(logical).strip()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def _quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def test_ac_build_008_unstable_discrepancy_is_open(tmp_path, monkeypatch, capsys):
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    repo_root = str(gen.parent)

    # Workspace with one conversation source.
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))
    duckdb_path = tmp_path / "factpull.duckdb"
    toml = ""
    toml += "[sources]\n"
    toml += "paths = [\"sources\"]\n"
    toml += "\n"
    toml += "[model]\n"
    toml += "provider = \"anthropic\"\n"
    toml += "\n"
    toml += "[output]\n"
    toml += "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake model CLI.
    counter_path = tmp_path / "extract_calls.txt"
    claude_path = tmp_path / "fake_claude.py"
    _write_fake_claude(claude_path, counter_path)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude_path))

    # Fake dmt.
    template_path = tmp_path / "template.duckdb"
    dmt_log = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt.py"
    _write_fake_dmt(dmt_path, dmt_log, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Build the conversation model the test uses for the template database.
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
    template_ledger = tmp_path / "template_ledger"
    template_ledger.mkdir()
    template_cache = tmp_path / "template_cache"
    template_cache.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=str(template_cache),
        passes=2,
        ledger_dir=str(template_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=repo_root,
    )
    model = field(conv, "model")

    con = duckdb.connect(str(template_path))
    try:
        for et in field(model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote_ident(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + _quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    # The build's own extraction calls are counted from the start.
    if counter_path.exists():
        counter_path.unlink()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert rc == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in captured.out.splitlines(), (
        "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute("SELECT entity_name FROM main.open_discrepancy").fetchall()
    finally:
        con.close()
    assert len(rows) == 1, rows
    assert rows[0][0] == "yellow case"