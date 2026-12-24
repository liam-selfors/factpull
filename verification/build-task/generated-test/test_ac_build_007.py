# hotdocs-criterion: sha256:355a2451fdebd43c00ef6d0c687cca5b7e74aa450532b408ec34bd8a81843fd0
import hashlib
import importlib.util
import json
import os
import stat
import sys
import types
from pathlib import Path

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


CLAUDE_OUTPUT = json.dumps({
    "type": "result",
    "is_error": False,
    "structured_output": {"facts": [
        {"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday",
         "quote": "ship Friday", "confidence": 0.9},
        {"kind": "entity", "entity_type": "risk", "entity_name": "x",
         "quote": "absent", "confidence": 0.9},
        {"kind": "entity", "entity_type": "risk", "entity_name": "y",
         "quote": "Friday", "confidence": 0.1},
    ]},
})

VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def duckdb_type(logical):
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
    fallback = {
        "integer": "INTEGER",
        "smallint": "SMALLINT",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "timestamp": "TIMESTAMP",
        "json": "JSON",
        "float32": "REAL",
        "float64": "DOUBLE",
    }
    return fallback.get(low, "VARCHAR")


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def write_executable(path, text):
    path.write_text(text, encoding="utf-8")
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_ac_build_007(tmp_path, monkeypatch, capsys):
    import duckdb

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_text(VTT, encoding="utf-8")
    duckdb_path = tmp_path / "factpull.duckdb"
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

    # Fake claude
    claude = tmp_path / "fake_claude"
    write_executable(
        claude,
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(CLAUDE_OUTPUT + "\n") + ")\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n",
    )

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    dmt = tmp_path / "fake_dmt"
    write_executable(
        dmt,
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(dmt_log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] == \"'\":\n"
        "                    v = v[1:-1].replace(\"''\", \"'\")\n"
        "                elif len(v) >= 2 and v[0] == v[-1] and v[0] == '\"':\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n",
    )

    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # Build the conversation model the same way, to create the template tables.
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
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
    ledger_tmp = tmp_path / "template-ledger"
    ledger_tmp.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(ledger_tmp),
        now="2026-01-01T00:00:00Z",
        repo_root=str(gen.parent),
    )
    conv_model = field(conv, "model")

    con = duckdb.connect(str(template))
    try:
        for et in field(conv_model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()
    lines = captured.out.splitlines()

    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, 2 rejected "
        "(low_confidence 1, span_not_found 1)"
    ) in lines, (rc, captured.out, captured.err)
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in lines, (rc, captured.out, captured.err)

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), (rc, captured.out, captured.err)
    runs = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(runs) == 2, runs
    assert sorted(field(r, "pass_no") for r in runs) == [1, 2], runs