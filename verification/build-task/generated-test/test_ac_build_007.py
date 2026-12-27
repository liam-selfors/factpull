# hotdocs-criterion: sha256:44cb8b808eb5c3a09fd95aae538857740c060e283850cc3ff03a3bb0e8745596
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


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"

CLAUDE_OUTPUT = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": [{"kind": "entity", "entity_type": "decision", '
    '"entity_name": "ship Friday", "quote": "ship Friday", "confidence": 0.9}, {"kind": "entity", "entity_type": "risk", '
    '"entity_name": "x", "quote": "absent", "confidence": 0.9}, {"kind": "entity", "entity_type": "risk", "entity_name": "y", '
    '"quote": "Friday", "confidence": 0.1}]}}'
)


def make_executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_fake_claude(tmp_path):
    path = tmp_path / "fake_claude"
    lines = [
        "#!" + sys.executable,
        "import sys",
        "try:",
        "    if not sys.stdin.isatty():",
        "        sys.stdin.read()",
        "except Exception:",
        "    pass",
        "sys.stdout.write(" + repr(CLAUDE_OUTPUT) + " + '\\n')",
        "sys.stdout.flush()",
        "sys.exit(0)",
    ]
    make_executable(path, "\n".join(lines) + "\n")
    return path


def write_fake_dmt(tmp_path, log_path, template_path):
    path = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[5:].strip()",
        "                if len(v) >= 2 and v[0] == \"'\" and v[-1] == \"'\":",
        "                    v = v[1:-1].replace(\"''\", \"'\")",
        "                elif len(v) >= 2 and v[0] == '\"' and v[-1] == '\"':",
        "                    v = v[1:-1]",
        "                target = v",
        "                break",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    make_executable(path, "\n".join(lines) + "\n")
    return path


def duckdb_type(logical):
    t = logical.strip()
    low = t.lower()
    if low == "string" or low.startswith("string("):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "timestamp":
        return "TIMESTAMP"
    if low == "boolean":
        return "BOOLEAN"
    if low == "date":
        return "DATE"
    if low == "float32":
        return "FLOAT"
    if low == "float64":
        return "DOUBLE"
    return "VARCHAR"


def quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def test_ac_build_007_conversation_build_prints_counts_and_records_two_passes(tmp_path, monkeypatch, capsys):
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    repo_root = str(gen.parent)

    # Workspace
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_text(VTT_TEXT, encoding="utf-8")
    duckdb_path = tmp_path / "factpull.duckdb"
    toml_text = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fakes
    claude = write_fake_claude(tmp_path)
    log_path = tmp_path / "dmt.log"
    template_path = tmp_path / "template.duckdb"
    dmt = write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # Conversation model from conversation-pipeline, with the same facts
    base = gen / "conversation-pipeline"
    cp_path = base / "conversation_pipeline.py"
    if not cp_path.is_file():
        cp_path = base / "conversation_pipeline" / "__init__.py"
    cp = load_module(str(cp_path), "conversation_pipeline")

    data = vtt_path.read_bytes()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    model_ledger = tmp_path / "model-ledger"
    model_ledger.mkdir()
    conv = cp.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(model_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")

    con = duckdb.connect(str(template_path))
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

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    captured = capsys.readouterr()
    out_lines = captured.out.splitlines()

    expected_read = (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, "
        "2 rejected (low_confidence 1, span_not_found 1)"
    )
    expected_disc = "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert expected_read in out_lines, (rc, captured.out, captured.err)
    assert expected_disc in out_lines, (rc, captured.out, captured.err)

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), (rc, captured.out, captured.err)
    runs = [
        json.loads(line)
        for line in runs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(runs) == 2, runs
    assert sorted(field(r, "pass_no") for r in runs) == [1, 2], runs