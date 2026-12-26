# hotdocs-criterion: sha256:a449f9dd6e18dd7a6fa8ebf0d3c8992532d3cf23ec2d8b20149fe0cb2b4c2696
"""AC-BUILD-007: a conversation build reports kept and rejected facts and the
discrepancy counts, and the ledger records one run per extraction pass."""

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


CLAUDE_REPLY = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": [{"kind": "entity", "entity_type": "decision", '
    '"entity_name": "ship Friday", "quote": "ship Friday", "confidence": 0.9}, {"kind": "entity", "entity_type": "risk", '
    '"entity_name": "x", "quote": "absent", "confidence": 0.9}, {"kind": "entity", "entity_type": "risk", "entity_name": "y", '
    '"quote": "Friday", "confidence": 0.1}]}}'
)

VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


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
    module_name = slug.replace("-", "_")
    local = Path(os.getcwd()) / "gen" / slug
    base = local if local.is_dir() else _gen_dir() / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _write_executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_fake_claude(tmp_path):
    script = tmp_path / "fake_claude.py"
    log = tmp_path / "claude.log"
    text = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "if sys.stdin is not None and not sys.stdin.isatty():\n"
        "    try:\n"
        "        sys.stdin.read()\n"
        "    except Exception:\n"
        "        pass\n"
        "with open(" + repr(str(log)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write('call\\n')\n"
        "sys.stdout.write(" + repr(CLAUDE_REPLY) + ")\n"
        "sys.stdout.write('\\n')\n"
        "sys.exit(0)\n"
    )
    _write_executable(script, text)
    return script


def _write_fake_dmt(tmp_path):
    script = tmp_path / "fake_dmt.py"
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    text = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply':\n"
        "    template = " + repr(str(template)) + "\n"
        "    if os.path.exists(template) and os.path.exists('profiles.yml'):\n"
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
        "            shutil.copyfile(template, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    _write_executable(script, text)
    return script


def _duckdb_type(logical):
    t = logical.strip()
    name = t.split("(", 1)[0].strip().lower()
    if name == "string":
        return "VARCHAR"
    if name == "bigint":
        return "BIGINT"
    if name == "decimal":
        m = re.match(r"decimal\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)", t, re.IGNORECASE)
        if m:
            return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
        return "DECIMAL"
    if name == "timestamp_tz":
        return "TIMESTAMPTZ"
    if name == "timestamp":
        return "TIMESTAMP"
    if name == "integer":
        return "INTEGER"
    if name == "smallint":
        return "SMALLINT"
    if name == "boolean":
        return "BOOLEAN"
    if name == "date":
        return "DATE"
    if name in ("float64",):
        return "DOUBLE"
    if name in ("float32",):
        return "REAL"
    return "VARCHAR"


def _create_template(tmp_path, vtt_path):
    pipeline = _load_dependency("conversation-pipeline")
    data = vtt_path.read_bytes()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "template-ledger"
    ledger_dir.mkdir()
    conv = pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
    )
    model = field(conv, "model")
    entity_types = field(model, "entity_types")
    assert entity_types, "the conversation model names no table"
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append('"' + field(f, "name") + '" ' + _duckdb_type(field(f, "type")))
            con.execute('CREATE TABLE main."' + field(et, "name") + '" (' + ", ".join(cols) + ")")
    finally:
        con.close()
    return template


def test_ac_build_007_conversation_counts_and_two_pass_runs(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    vtt = sources / "standup.vtt"
    vtt.write_text(VTT_TEXT, encoding="utf-8")

    duckdb_path = tmp_path / "out.duckdb"
    (w / "factpull.toml").write_text(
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

    claude = _write_fake_claude(tmp_path)
    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    _create_template(tmp_path, vtt)
    capsys.readouterr()

    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    lines = out.splitlines()

    expected_read = (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, 2 rejected "
        "(low_confidence 1, span_not_found 1)"
    )
    expected_disc = "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert expected_read in lines, "rc=" + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err
    assert expected_disc in lines, "rc=" + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), "no runs.jsonl; stderr:\n" + err
    runs = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(runs) == 2, runs
    assert sorted(r["pass_no"] for r in runs) == [1, 2], runs