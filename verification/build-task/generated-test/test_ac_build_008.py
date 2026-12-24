# hotdocs-criterion: sha256:49c446ede7a79720e4a180a70e2b2ef597d87cab1b26c3a2f2af70de8062f3cc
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


def gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    base = gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    return load_module(str(path), module_name)


def make_executable(path):
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_fake_claude(tmp_path):
    script = tmp_path / "fake_claude.py"
    counter = tmp_path / "claude_extract_calls.txt"
    text = (
        "#!" + sys.executable + "\n"
        "import json\n"
        "import os\n"
        "import sys\n"
        "COUNTER = " + repr(str(counter)) + "\n"
        "FACTS = json.loads(" + repr(json.dumps(FACTS)) + ")\n"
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
        "    n = 0\n"
        "    if os.path.exists(COUNTER):\n"
        "        with open(COUNTER) as f:\n"
        "            n = len([l for l in f.read().splitlines() if l.strip()])\n"
        "    with open(COUNTER, 'a') as f:\n"
        "        f.write('call\\n')\n"
        "    n += 1\n"
        "    out = {'facts': FACTS if n == 1 else FACTS[:1]}\n"
        "print(json.dumps({'type': 'result', 'is_error': False, 'structured_output': out}))\n"
        "sys.exit(0)\n"
    )
    script.write_text(text, encoding="utf-8")
    make_executable(script)
    return script


def write_fake_dmt(tmp_path):
    script = tmp_path / "fake_dmt.py"
    log = tmp_path / "dmt_log.txt"
    template = tmp_path / "template.duckdb"
    text = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import re\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f.read().splitlines():\n"
        "            m = re.match(r'^\\s*path:\\s*(.*)$', line)\n"
        "            if m:\n"
        "                target = m.group(1).strip()\n"
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\\'', '\"'):\n"
        "                    target = target[1:-1]\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(text, encoding="utf-8")
    make_executable(script)
    return script


def duck_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    m = re.fullmatch(r"decimal\(\s*(\d+)\s*,\s*(\d+)\s*\)", t)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "integer":
        return "INTEGER"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    return "VARCHAR"


def fake_call(*args, **kwargs):
    schema = kwargs.get("schema")
    if schema is None:
        dicts = [a for a in args if isinstance(a, dict)]
        schema = dicts[0] if dicts else (args[2] if len(args) > 2 else "")
    text = schema if isinstance(schema, str) else json.dumps(schema, default=str)
    if "pairs" in text:
        return {"pairs": []}
    if "groups" in text:
        return {"groups": []}
    if "links" in text:
        return {"links": []}
    return {"facts": json.loads(json.dumps(FACTS))}


def make_template(tmp_path, vtt_path, repo_root):
    cp = load_dependency("conversation-pipeline")
    data = vtt_path.read_bytes()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "template_ledger"
    ledger_dir.mkdir()
    build = cp.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
        call=fake_call,
        repo_root=repo_root,
    )
    model = field(build, "model")
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for et in field(model, "entity_types"):
            name = field(et, "name")
            cols = []
            for fl in field(et, "fields"):
                cols.append('"' + field(fl, "name") + '" ' + duck_type(field(fl, "type")))
            con.execute('CREATE TABLE main."' + name + '" (' + ", ".join(cols) + ")")
    finally:
        con.close()
    return template


def test_ac_build_008_unstable_discrepancy_reported_and_loaded(tmp_path, monkeypatch, capsys):
    repo_root = str(gen_dir().parent)

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt = w / "sources" / "standup.vtt"
    vtt.write_bytes(VTT_TEXT.encode("utf-8"))
    (w / "factpull.toml").write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = \"factpull.duckdb\"\n",
        encoding="utf-8",
    )

    claude = write_fake_claude(tmp_path)
    dmt = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    make_template(tmp_path, vtt, repo_root)
    capsys.readouterr()

    code = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert code == 0, captured.err
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in captured.out.splitlines(), captured.out

    con = duckdb.connect(str(w / "factpull.duckdb"), read_only=True)
    try:
        rows = con.execute("SELECT entity_name FROM main.open_discrepancy").fetchall()
    finally:
        con.close()
    assert rows == [("yellow case",)]