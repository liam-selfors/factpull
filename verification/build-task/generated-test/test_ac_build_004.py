# hotdocs-criterion: sha256:fa8762ddd42f87be1cfd3a61510bd290e6d174f062560d763fafe39252bbbd53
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


def _duckdb_type(logical):
    t = str(logical).strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t.startswith("decimal"):
        return t.upper()
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "date":
        return "DATE"
    if t == "boolean":
        return "BOOLEAN"
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def _quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os, shutil, sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + chr(10))",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip().strip(chr(39)).strip(chr(34))",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script.write_text("\n".join(lines), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_004_conversation_only_build(tmp_path, monkeypatch, capsys):
    repo_root = str(_gen_dir().parent)

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    duckdb_path = out_dir / "factpull.duckdb"

    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Build the conversation model for the same source, model None, fresh ledger dir.
    conversation_pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    fresh_ledger = tmp_path / "fresh_ledger"
    fresh_ledger.mkdir()
    fresh_cache = tmp_path / "fresh_cache"
    fresh_cache.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model=None,
        cache_dir=str(fresh_cache),
        ledger_dir=str(fresh_ledger),
        now="2026-01-01T00:00:00Z",
        tables=[],
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")

    # Create every table the conversation model names in the template DuckDB file.
    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        for entity in field(conv_model, "entity_types"):
            cols = []
            for fld in field(entity, "fields"):
                cols.append(_quote_ident(field(fld, "name")) + " " + _duckdb_type(field(fld, "type")))
            con.execute(
                "CREATE TABLE main." + _quote_ident(field(entity, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    out_lines = captured.out.splitlines()
    assert len(out_lines) >= 4, captured.out
    assert out_lines[0] == "Read 0 table(s) from 0 source(s); skipped 0 source(s) of other kinds"
    assert out_lines[1] == "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    assert out_lines[2] == "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert out_lines[3].startswith("Model: 17 entities, 15 relationships -> ")

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute("SELECT text FROM main.message").fetchall()
    finally:
        con.close()
    assert rows == [("We ship Friday.",)]

    logged = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line]
    positions = []
    start = 0
    for cmd in ["compile", "plan", "apply", "test"]:
        assert cmd in logged[start:], logged
        idx = logged.index(cmd, start)
        positions.append(idx)
        start = idx + 1
    assert positions == sorted(positions)