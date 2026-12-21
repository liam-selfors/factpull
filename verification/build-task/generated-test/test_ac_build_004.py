# hotdocs-criterion: sha256:9b48bc975631da0394435898be648ea43f4492d5c093a99ac120afdbcad109d9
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
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _duckdb_type(logical):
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
    m = re.fullmatch(r"decimal\((\d+)\s*,\s*(\d+)\)", low)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "timestamp":
        return "TIMESTAMP"
    if low == "date":
        return "DATE"
    if low == "boolean":
        return "BOOLEAN"
    if low in ("float64", "double"):
        return "DOUBLE"
    if low == "float32":
        return "REAL"
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def test_ac_build_004_conversation_only_build(tmp_path, monkeypatch, capsys):
    gen = _gen_dir()
    tool_root = str(gen.parent)

    # Workspace
    workspace = tmp_path / "ws"
    sources_dir = workspace / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))

    duckdb_path = tmp_path / "factpull.duckdb"
    toml_text = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    dmt_script = tmp_path / "fake_dmt"
    script = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "with open(" + repr(str(dmt_log)) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write((sys.argv[1] if len(sys.argv) > 1 else '') + '\\n')\n"
        + "if len(sys.argv) > 1 and sys.argv[1] == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    dmt_script.write_text(script, encoding="utf-8")
    dmt_script.chmod(dmt_script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))

    # Build the conversation model the same way, to create its tables
    conversation_pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(VTT_TEXT.encode("utf-8")).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_tmp = tmp_path / "ledger-tmp"
    ledger_tmp.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model=None,
        cache_dir=str(tmp_path / "llm-tmp"),
        ledger_dir=str(ledger_tmp),
        now="2026-01-01T00:00:00Z",
        repo_root=tool_root,
    )
    conv_model = field(conv, "model")

    con = duckdb.connect(str(duckdb_path))
    try:
        for et in field(conv_model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote(field(f, "name")) + " " + _duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert code == 0, captured.err
    lines = captured.out.splitlines()
    assert len(lines) >= 4, captured.out
    assert lines[0] == "Read 0 table(s) from 0 source(s); skipped 0 source(s) of other kinds"
    assert lines[1] == (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    )
    assert lines[2] == "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert lines[3].startswith("Model: 17 entities, 15 relationships -> "), lines[3]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "We ship Friday."

    log_lines = [l for l in dmt_log.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert log_lines == ["compile", "plan", "apply", "test"]