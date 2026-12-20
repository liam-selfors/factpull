# hotdocs-criterion: sha256:add06efa46bc054503f1440bc6bf1c18326435a8e34ad15d17ddc665b7b88ebc
import hashlib
import importlib.util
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
    lower = t.lower()
    if lower.startswith("string"):
        return "VARCHAR"
    if lower == "bigint":
        return "BIGINT"
    if lower == "integer":
        return "INTEGER"
    if lower == "smallint":
        return "SMALLINT"
    if lower.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if lower == "timestamp_tz":
        return "TIMESTAMPTZ"
    if lower == "timestamp":
        return "TIMESTAMP"
    if lower == "boolean":
        return "BOOLEAN"
    if lower == "date":
        return "DATE"
    if lower == "float64":
        return "DOUBLE"
    if lower == "float32":
        return "FLOAT"
    return "VARCHAR"


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_004_conversation_only_build(tmp_path, monkeypatch, capsys):
    repo_root = str(_gen_dir().parent)

    workspace = tmp_path / "w"
    sources_dir = workspace / "sources"
    sources_dir.mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"

    toml_text = (
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    vtt_text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt_path = sources_dir / "standup.vtt"
    vtt_path.write_bytes(vtt_text.encode("utf-8"))

    # Build the conversation model the same way the build would, to create its tables.
    pipeline = _load_dependency("conversation-pipeline")
    fixture_ledger = tmp_path / "fixture_ledger"
    fixture_ledger.mkdir()
    fixture_cache = tmp_path / "fixture_cache"
    fixture_cache.mkdir()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    conv = pipeline.build_conversations(
        [source],
        model=None,
        cache_dir=str(fixture_cache),
        max_chars=6000,
        min_confidence=0.5,
        reserved=[],
        passes=2,
        ledger_dir=str(fixture_ledger),
        now="2026-01-01T00:00:00Z",
        tables=[],
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")

    con = duckdb.connect(str(duckdb_path))
    try:
        for entity in field(conv_model, "entity_types"):
            cols = []
            for f in field(entity, "fields"):
                cols.append('"' + field(f, "name") + '" ' + _duck_type(field(f, "type")))
            con.execute(
                'CREATE TABLE IF NOT EXISTS main."' + field(entity, "name") + '" (' + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    dmt_log = tmp_path / "dmt.log"
    fake_dmt = _write_fake_dmt(tmp_path, dmt_log)
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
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

    logged = [ln.strip() for ln in dmt_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
    expected = ["compile", "plan", "apply", "test"]
    position = 0
    for entry in logged:
        if position < len(expected) and entry == expected[position]:
            position += 1
    assert position == len(expected), logged