# hotdocs-criterion: sha256:66f3d262fcf45d1af9fd48523d0d1fe948148fd4757fb0be8fc5291321065572
import copy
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


FACTS = [
    {"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday",
     "quote": "ship Friday", "confidence": 0.9},
    {"kind": "entity", "entity_type": "risk", "entity_name": "yellow case",
     "quote": "the yellow case", "confidence": 0.9},
]

VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def make_executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_fake_claude(path, count_file):
    src = (
        "#!" + sys.executable + "\n"
        "import json, os, sys\n"
        "COUNT = " + repr(str(count_file)) + "\n"
        "FACTS = " + repr(FACTS) + "\n"
        "args = sys.argv[1:]\n"
        "schema = ''\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a.split('=', 1)[1]\n"
        "try:\n"
        "    if not sys.stdin.isatty():\n"
        "        sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
        "if 'pairs' in schema:\n"
        "    out = {'pairs': []}\n"
        "elif 'groups' in schema:\n"
        "    out = {'groups': []}\n"
        "elif 'links' in schema:\n"
        "    out = {'links': []}\n"
        "else:\n"
        "    n = 0\n"
        "    if os.path.exists(COUNT):\n"
        "        with open(COUNT, encoding='utf-8') as f:\n"
        "            n = int(f.read().strip() or '0')\n"
        "    n += 1\n"
        "    with open(COUNT, 'w', encoding='utf-8') as f:\n"
        "        f.write(str(n))\n"
        "    out = {'facts': FACTS if n == 1 else FACTS[:1]}\n"
        "sys.stdout.write(json.dumps({'type': 'result', 'is_error': False, 'structured_output': out}) + '\\n')\n"
        "sys.exit(0)\n"
    )
    make_executable(path, src)


def write_fake_dmt(path, log_file, template):
    src = (
        "#!" + sys.executable + "\n"
        "import os, shutil, sys\n"
        "LOG = " + repr(str(log_file)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "QUOTES = " + repr("'\"") + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[5:].strip().strip(QUOTES)\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    make_executable(path, src)


def duck_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t.startswith("decimal"):
        return "DECIMAL" + logical.strip()[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    return "VARCHAR"


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def fake_call(*args, **kwargs):
    schema = args[2] if len(args) > 2 else kwargs.get("schema")
    text = schema if isinstance(schema, str) else json.dumps(schema)
    if "pairs" in text:
        return {"pairs": []}
    if "groups" in text:
        return {"groups": []}
    if "links" in text:
        return {"links": []}
    return {"facts": copy.deepcopy(FACTS)}


def test_ac_build_008(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(VTT.encode("utf-8"))

    duckdb_path = tmp_path / "factpull.duckdb"
    (workspace / "factpull.toml").write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    count_file = tmp_path / "claude_count.txt"
    claude = tmp_path / "fake_claude"
    write_fake_claude(claude, count_file)

    template = tmp_path / "template.duckdb"
    dmt_log = tmp_path / "dmt_log.txt"
    dmt = tmp_path / "fake_dmt"
    write_fake_dmt(dmt, dmt_log, template)

    # Build the conversation model for standup.vtt to create the template tables.
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    conversation_pipeline = load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    model_ledger = tmp_path / "model-ledger"
    model_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(model_ledger),
        call=fake_call,
        repo_root=str(repo_root),
    )
    model = field(conv, "model")
    con = duckdb.connect(str(template))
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

    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    capsys.readouterr()

    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=str(repo_root))
    out, err = capsys.readouterr()

    assert code == 0, "stdout:\n" + out + "\nstderr:\n" + err
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in out.splitlines(), out

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute('SELECT entity_name FROM main."open_discrepancy"').fetchall()
    finally:
        con.close()
    assert rows == [("yellow case",)]