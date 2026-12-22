# hotdocs-criterion: sha256:280d3ae861dcddc5e9df2b8ad30510325b17296b3962fec3230f6c8284dc62f7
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


CLAUDE_REPLY = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": ['
    '{"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday", '
    '"quote": "ship Friday", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "x", '
    '"quote": "absent", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "y", '
    '"quote": "Friday", "confidence": 0.1}]}}'
)

VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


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
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _make_executable(path, text):
    path.write_text(text, encoding="utf-8")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_fake_claude(tmp_path):
    script = tmp_path / "fake_claude.py"
    log = tmp_path / "claude.log"
    text = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "REPLY = " + repr(CLAUDE_REPLY) + "\n"
        "try:\n"
        "    if not sys.stdin.isatty():\n"
        "        sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write('call\\n')\n"
        "sys.stdout.write(REPLY + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    _make_executable(script, text)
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
        "LOG = " + repr(str(log)) + "\n"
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
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):\n"
        "                    target = target[1:-1]\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    _make_executable(script, text)
    return script


def _duck_type(logical):
    t = logical.strip()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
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
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def _make_template(tmp_path, vtt_path):
    cp = _load_dependency("conversation-pipeline")
    content_hash = hashlib.sha256(vtt_path.read_bytes()).hexdigest()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=content_hash,
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "template_ledger"
    ledger_dir.mkdir()
    conv = cp.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
        repo_root=str(_gen_dir().parent),
    )
    model = field(conv, "model")
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for entity in field(model, "entity_types"):
            cols = []
            for fld in field(entity, "fields"):
                cols.append(_quote(field(fld, "name")) + " " + _duck_type(field(fld, "type")))
            con.execute(
                "CREATE TABLE main." + _quote(field(entity, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()
    return template


def test_ac_build_007_conversation_counts_and_two_ledger_runs(tmp_path, monkeypatch, capsys):
    claude = _write_fake_claude(tmp_path)
    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt = w / "sources" / "standup.vtt"
    vtt.write_text(VTT_TEXT, encoding="utf-8")
    duckdb_path = tmp_path / "out.duckdb"
    (w / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[extract]\n"
        "passes = 2\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    _make_template(tmp_path, vtt)
    capsys.readouterr()

    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    lines = out.splitlines()

    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); "
        "1 fact(s) kept, 2 rejected (low_confidence 1, span_not_found 1)"
    ) in lines, "stdout:\n" + out + "\nstderr:\n" + err
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in lines, (
        "stdout:\n" + out + "\nstderr:\n" + err
    )
    assert rc == 0, "stdout:\n" + out + "\nstderr:\n" + err

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file()
    runs = [
        json.loads(line)
        for line in runs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(runs) == 2
    assert sorted(field(r, "pass_no") for r in runs) == [1, 2]