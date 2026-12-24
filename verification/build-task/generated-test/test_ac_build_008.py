# hotdocs-criterion: sha256:05a5d533fcf9fc44e8cc24dfefda1efab6bf80ad4fbc2d27b913bfcb4767dc9d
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


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _duck_type(logical):
    t = logical.strip()
    low = t.lower()
    if low == "string" or low.startswith("string("):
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
        return "REAL"
    return "VARCHAR"


def _schema_text(args, kwargs):
    parts = []
    for a in args:
        if isinstance(a, dict):
            parts.append(json.dumps(a, sort_keys=True))
    for k, v in kwargs.items():
        if isinstance(v, dict):
            parts.append(json.dumps(v, sort_keys=True))
    return " ".join(parts)


def _template_call(*args, **kwargs):
    schema = _schema_text(args, kwargs)
    if "pairs" in schema:
        return {"pairs": []}
    if "groups" in schema:
        return {"groups": []}
    if "links" in schema:
        return {"links": []}
    return {"facts": [dict(FACT_DECISION), dict(FACT_RISK)]}


def _write_exec(path, text):
    path.write_text(text, encoding="utf-8")
    os.chmod(str(path), os.stat(str(path)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_ac_build_008_unstable_discrepancy_is_reported_and_loaded(tmp_path, monkeypatch, capsys):
    # Workspace
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))
    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake claude
    count_file = tmp_path / "extract_calls.txt"
    claude_path = tmp_path / "fake_claude.py"
    claude_src = (
        "#!" + sys.executable + "\n"
        "import json\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "schema = ''\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a[len('--json-schema='):]\n"
        "def out(structured):\n"
        "    sys.stdout.write(json.dumps({'type': 'result', 'is_error': False, 'structured_output': structured}) + '\\n')\n"
        "    sys.stdout.flush()\n"
        "if 'pairs' in schema:\n"
        "    out({'pairs': []})\n"
        "elif 'groups' in schema:\n"
        "    out({'groups': []})\n"
        "elif 'links' in schema:\n"
        "    out({'links': []})\n"
        "else:\n"
        "    count_path = " + repr(str(count_file)) + "\n"
        "    try:\n"
        "        with open(count_path, encoding='utf-8') as f:\n"
        "            n = len([x for x in f.read().splitlines() if x.strip()])\n"
        "    except OSError:\n"
        "        n = 0\n"
        "    with open(count_path, 'a', encoding='utf-8') as f:\n"
        "        f.write('call\\n')\n"
        "    first = " + repr(FACT_DECISION) + "\n"
        "    second = " + repr(FACT_RISK) + "\n"
        "    if n == 0:\n"
        "        out({'facts': [first, second]})\n"
        "    else:\n"
        "        out({'facts': [first]})\n"
        "sys.exit(0)\n"
    )
    _write_exec(claude_path, claude_src)

    # Fake dmt
    dmt_log = tmp_path / "dmt_log.txt"
    template = tmp_path / "template.duckdb"
    dmt_path = tmp_path / "fake_dmt.py"
    dmt_src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(dmt_log)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply':\n"
        "    tpl = " + repr(str(template)) + "\n"
        "    if os.path.exists(tpl) and os.path.exists('profiles.yml'):\n"
        "        target = None\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    v = s[len('path:'):].strip()\n"
        "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                        v = v[1:-1]\n"
        "                    target = v\n"
        "                    break\n"
        "        if target:\n"
        "            shutil.copyfile(tpl, target)\n"
        "if arg == 'test':\n"
        "    sys.stdout.write('Tests: 1 passed, 0 failed, 0 errored\\n')\n"
        "sys.exit(0)\n"
    )
    _write_exec(dmt_path, dmt_src)

    # Template DuckDB from the conversation model
    conversation_pipeline = _load_dep("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    tpl_ledger = tmp_path / "tpl-ledger"
    tpl_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(tpl_ledger),
        now="2026-01-01T00:00:00Z",
        call=_template_call,
        repo_root=str(_gen_dir().parent),
    )
    conv_model = field(conv, "model")
    con = duckdb.connect(str(template))
    try:
        for et in field(conv_model, "entity_types"):
            cols = []
            for fl in field(et, "fields"):
                cols.append('"' + field(fl, "name") + '" ' + _duck_type(field(fl, "type")))
            con.execute('CREATE TABLE IF NOT EXISTS main."' + field(et, "name") + '" (' + ", ".join(cols) + ")")
    finally:
        con.close()

    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude_path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert code == 0, captured.err
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in captured.out.splitlines(), captured.out

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute("SELECT entity_name FROM main.open_discrepancy").fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "yellow case"