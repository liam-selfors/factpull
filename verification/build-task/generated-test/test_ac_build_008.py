# hotdocs-criterion: sha256:15e11dd38128bf818761abd3bf623d29a93037304490bb4b0462aef9652d73b9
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


VTT_TEXT = (
    "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n"
    "<v Ada>We ship Friday. Risk: the yellow case.\n"
)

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_gen():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _dep_root(slug):
    cwd = Path.cwd()
    if (cwd / "gen" / slug).is_dir():
        return cwd
    return _tool_gen().parent


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    root = _dep_root(slug)
    base = root / "gen" / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing, root
    return load_module(str(path), module_name), root


def _duck_type(logical):
    t = str(logical).strip()
    low = t.lower()
    if low == "string" or low.startswith("string("):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low.startswith("decimal("):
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


def _qi(name):
    return '"' + str(name).replace('"', '""') + '"'


def _make_executable(path):
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_fake_claude(tmp_path):
    script = tmp_path / "fake_claude.py"
    count_file = tmp_path / "claude_extract_count.txt"
    src = (
        "#!" + sys.executable + "\n"
        "import json\n"
        "import os\n"
        "import select\n"
        "import sys\n"
        "COUNT = " + repr(str(count_file)) + "\n"
        "FIRST = " + repr([FACT_DECISION, FACT_RISK]) + "\n"
        "LATER = " + repr([FACT_DECISION]) + "\n"
        "args = sys.argv[1:]\n"
        "schema = None\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a.split('=', 1)[1]\n"
        "if schema is None:\n"
        "    schema = ' '.join(args)\n"
        "try:\n"
        "    if sys.stdin is not None and not sys.stdin.isatty():\n"
        "        r, _, _ = select.select([sys.stdin], [], [], 2)\n"
        "        if r:\n"
        "            sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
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
        "    if os.path.exists(COUNT):\n"
        "        with open(COUNT) as f:\n"
        "            text = f.read().strip()\n"
        "        n = int(text) if text else 0\n"
        "    n += 1\n"
        "    with open(COUNT, 'w') as f:\n"
        "        f.write(str(n))\n"
        "    emit({'facts': FIRST if n == 1 else LATER})\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    _make_executable(script)
    return script


def _write_fake_dmt(tmp_path):
    script = tmp_path / "fake_dmt.py"
    log = tmp_path / "dmt_log.txt"
    template = tmp_path / "template.duckdb"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in '\\'\"':\n"
        "                    v = v[1:-1]\n"
        "                path = v\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    _make_executable(script)
    return script


def _stand_in_call(*args, **kwargs):
    if len(args) > 2:
        schema = args[2]
    else:
        schema = kwargs.get("schema")
    text = json.dumps(schema, sort_keys=True) if not isinstance(schema, str) else schema
    if "pairs" in text:
        return {"pairs": []}
    if "groups" in text:
        return {"groups": []}
    if "links" in text:
        return {"links": []}
    return {"facts": [dict(FACT_DECISION), dict(FACT_RISK)]}


def _create_template(tmp_path, vtt_path):
    conversation_pipeline, root = _load_dependency("conversation-pipeline")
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
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=None,
        passes=2,
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
        call=_stand_in_call,
        tables=[],
        repo_root=str(root),
    )
    model = field(conv, "model")
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for entity in field(model, "entity_types"):
            cols = []
            for f in field(entity, "fields"):
                cols.append(_qi(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + _qi(field(entity, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()
    return template


def test_ac_build_008_unstable_discrepancy_open(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))

    duckdb_path = tmp_path / "out.duckdb"
    (workspace / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    claude = _write_fake_claude(tmp_path)
    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    _create_template(tmp_path, vtt_path)
    capsys.readouterr()

    code = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert code == 0, captured.out + "\n" + captured.err
    lines = captured.out.splitlines()
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in lines, captured.out

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute("SELECT entity_name FROM main.open_discrepancy").fetchall()
    finally:
        con.close()
    assert rows == [("yellow case",)]