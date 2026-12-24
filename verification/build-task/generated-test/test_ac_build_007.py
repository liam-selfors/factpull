# hotdocs-criterion: sha256:ddd6ffa93102ea3f729994b06d34e2c550236785422237b9778c90e3e1ff7d52
import hashlib
import importlib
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


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"

REPLY = {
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


def _make_executable(path):
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_fake_claude(path):
    text = json.dumps(REPLY)
    src = "\n".join([
        "#!" + sys.executable,
        "import sys",
        "sys.stdout.write(" + repr(text) + ")",
        "sys.stdout.write(" + repr("\n") + ")",
        "sys.stdout.flush()",
        "sys.exit(0)",
        "",
    ])
    path.write_text(src, encoding="utf-8")
    _make_executable(path)


def _write_fake_dmt(path, log_path, template_path):
    src = "\n".join([
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:",
        "    f.write(arg + " + repr("\n") + ")",
        "if arg == 'apply' and os.path.exists(" + repr(str(template_path)) + "):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as pf:",
        "        for line in pf:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip().strip(" + repr("'\"") + ")",
        "    if target:",
        "        shutil.copyfile(" + repr(str(template_path)) + ", target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ])
    path.write_text(src, encoding="utf-8")
    _make_executable(path)


def _duck_type(logical):
    t = str(logical).strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    other = {
        "integer": "INTEGER",
        "smallint": "SMALLINT",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "timestamp": "TIMESTAMP",
        "float32": "REAL",
        "float64": "DOUBLE",
        "json": "VARCHAR",
    }
    return other.get(t, "VARCHAR")


def _load_conversation_pipeline():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "conversation-pipeline"
    path = base / "conversation_pipeline.py"
    if not path.is_file():
        path = base / "conversation_pipeline" / "__init__.py"
    return load_module(str(path), "conversation_pipeline"), gen.parent


def test_ac_build_007_conversation_counts_and_two_ledger_runs(tmp_path, monkeypatch, capsys):
    # Workspace
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    vtt = sources / "standup.vtt"
    vtt.write_bytes(VTT_TEXT.encode("utf-8"))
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

    # Fake model CLI
    claude = tmp_path / "fake_claude"
    _write_fake_claude(claude)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    dmt = tmp_path / "fake_dmt"
    _write_fake_dmt(dmt, dmt_log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # Build the conversation model the test creates tables from
    cp, tool_root = _load_conversation_pipeline()
    content_hash = hashlib.sha256(vtt.read_bytes()).hexdigest()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt),
        content_hash=content_hash,
        media_type="text/vtt",
        meta={},
    )
    side_ledger = tmp_path / "side-ledger"
    side_ledger.mkdir()
    conv = cp.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(side_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(tool_root),
    )
    model = field(conv, "model")

    duckdb = importlib.import_module("duckdb")
    con = duckdb.connect(str(template))
    try:
        for et in field(model, "entity_types"):
            cols = []
            for fd in field(et, "fields"):
                cols.append('"' + field(fd, "name") + '" ' + _duck_type(field(fd, "type")))
            con.execute(
                'CREATE TABLE "main"."' + field(et, "name") + '" (' + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()

    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()
    lines = captured.out.splitlines()

    detail = "rc=" + repr(rc) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, "
        "2 rejected (low_confidence 1, span_not_found 1)"
    ) in lines, detail
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in lines, detail

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), detail
    runs = [json.loads(l) for l in runs_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(runs) == 2, runs
    assert sorted(field(r, "pass_no") for r in runs) == [1, 2], runs