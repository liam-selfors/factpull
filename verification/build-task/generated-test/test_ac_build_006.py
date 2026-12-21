# hotdocs-criterion: sha256:79247a7fbd5f93620715ea0a27abfb1a4bd94be680e280f585420d8d5a7c1546
import hashlib
import importlib.util
import os
import stat
import sys
import tempfile
import types
from pathlib import Path

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    candidates = []
    local = Path.cwd() / "gen" / slug
    if local.is_dir():
        candidates.append(local)
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    candidates.append(gen / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat, module_name
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg, module_name
    raise AssertionError("dependency not found: " + slug)


def _load_dependency(slug):
    path, module_name = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _duck_type(logical):
    text = logical.strip()
    low = text.lower()
    if low.startswith("string"):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low.startswith("decimal"):
        return "DECIMAL" + text[len("decimal"):]
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    fallback = {
        "integer": "INTEGER",
        "smallint": "SMALLINT",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "timestamp": "TIMESTAMP",
        "float64": "DOUBLE",
        "float32": "REAL",
        "json": "VARCHAR",
    }
    return fallback.get(low, "VARCHAR")


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def test_ac_build_006_tables_and_conversation(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (sources / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_path = sources / "standup.vtt"
    vtt_bytes = VTT_TEXT.encode("utf-8")
    vtt_path.write_bytes(vtt_bytes)

    duckdb_path = tmp_path / "factpull.duckdb"
    toml_text = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    dmt_script = tmp_path / "fake_dmt.sh"
    script = (
        "#!/bin/sh\n"
        + "echo \"$1\" >> " + repr(str(dmt_log)) + "\n"
        + "if [ \"$1\" = \"test\" ]; then\n"
        + "  echo \"Tests: 1 passed, 0 failed, 0 errored\"\n"
        + "fi\n"
        + "exit 0\n"
    )
    dmt_script.write_text(script, encoding="utf-8")
    dmt_script.chmod(dmt_script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))

    # Conversation model from the real conversation pipeline
    conversation_pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path.resolve()),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tempfile.mkdtemp(dir=str(tmp_path), prefix="ledger-")
    conv = conversation_pipeline.build_conversations(
        [source],
        model=None,
        reserved=["t", "t_2", "t_3"],
        ledger_dir=ledger_dir,
        now="2026-01-01T00:00:00Z",
    )
    conv_model = field(conv, "model")
    entity_types = field(conv_model, "entity_types")

    con = duckdb.connect(str(duckdb_path))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _quote(name) + " (id BIGINT)")
        for et in entity_types:
            cols = []
            for fld in field(et, "fields"):
                cols.append(_quote(field(fld, "name")) + " " + _duck_type(field(fld, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(workspace)])
    out = capsys.readouterr().out

    assert code == 0, out
    lines = out.splitlines()
    assert len(lines) >= 4, out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), out
    assert lines[3].startswith("Model: 20 entities, "), out

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT count(*) FROM main." + _quote(name)).fetchone()[0]
            assert count == 1, name
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
        assert rows == [("We ship Friday.",)]
    finally:
        con.close()