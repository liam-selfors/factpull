# hotdocs-criterion: sha256:f9ae24d0116e8b7c16c949b112d89baf99ea9ffedd0a8425596b87012ef2110f
import hashlib
import importlib.util
import json
import os
import stat
import sys
import types
from pathlib import Path

import build_task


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
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _duck_type(logical):
    t = logical.strip()
    low = t.lower()
    if low == "string" or low.startswith("string("):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low.startswith("decimal("):
        return "DECIMAL" + t[len("decimal"):]
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "timestamp":
        return "TIMESTAMP"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low == "boolean":
        return "BOOLEAN"
    if low == "date":
        return "DATE"
    if low == "float64":
        return "DOUBLE"
    if low == "float32":
        return "REAL"
    return "VARCHAR"


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def _make_executable(path):
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_ac_build_007(tmp_path, monkeypatch, capsys):
    import duckdb

    # Workspace
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    vtt_text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(vtt_text.encode("utf-8"))
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake Claude
    reply = {
        "type": "result",
        "is_error": False,
        "structured_output": {
            "facts": [
                {"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday",
                 "quote": "ship Friday", "confidence": 0.9},
                {"kind": "entity", "entity_type": "risk", "entity_name": "x",
                 "quote": "absent", "confidence": 0.9},
                {"kind": "entity", "entity_type": "risk", "entity_name": "y",
                 "quote": "Friday", "confidence": 0.1},
            ]
        },
    }
    reply_text = json.dumps(reply)
    claude_script = tmp_path / "fake_claude.py"
    claude_script.write_text(
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(reply_text) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    _make_executable(claude_script)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude_script))

    # Fake dmt
    template = tmp_path / "template.duckdb"
    dmt_log = tmp_path / "dmt.log"
    dmt_script = tmp_path / "fake_dmt.py"
    dmt_script.write_text(
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(dmt_log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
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
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    _make_executable(dmt_script)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))

    # Build the conversation model the same way, to create the tables
    conversation_pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_text.encode("utf-8")).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    side_ledger = tmp_path / "side_ledger"
    side_ledger.mkdir()
    side_cache = tmp_path / "side_cache"
    side_cache.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=str(side_cache),
        passes=2,
        ledger_dir=str(side_ledger),
        now="2026-01-01T00:00:00Z",
    )
    model = field(conv, "model")
    entity_types = field(model, "entity_types")
    assert entity_types, "conversation model names no table"

    con = duckdb.connect(str(template))
    try:
        for et in entity_types:
            cols = []
            for fld in field(et, "fields"):
                cols.append(_quote_ident(field(fld, "name")) + " " + _duck_type(field(fld, "type")))
            con.execute(
                "CREATE TABLE main." + _quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    # Run the build
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()
    lines = captured.out.splitlines()

    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, 2 rejected "
        "(low_confidence 1, span_not_found 1)"
    ) in lines, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err + "\nrc: " + repr(rc)
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in lines, (
        "stdout:\n" + captured.out + "\nstderr:\n" + captured.err + "\nrc: " + repr(rc)
    )

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), "missing " + str(runs_path)
    runs = [
        json.loads(line)
        for line in runs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(runs) == 2, runs
    assert sorted(int(field(r, "pass_no")) for r in runs) == [1, 2], runs