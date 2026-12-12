# hotdocs-criterion: sha256:286156ef13bb14e7f99dcfc75e96574258b2805613aebe9571630da12fb2fd98
import hashlib
import importlib.util
import json
import os
import shlex
import stat
import sys
import types
from datetime import datetime, timezone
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


def gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def duck_type(logical):
    t = logical.strip()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "date":
        return "DATE"
    if t == "boolean":
        return "BOOLEAN"
    if t in ("float64", "float32"):
        return "DOUBLE"
    return "VARCHAR"


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (sources / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_bytes = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(vtt_bytes)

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
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt.sh"
    script_text = (
        "#!/bin/sh\n"
        + "echo \"$1\" >> " + shlex.quote(str(log_path)) + "\n"
        + "if [ \"$1\" = \"test\" ]; then\n"
        + "  echo \"Tests: 1 passed, 0 failed, 0 errored\"\n"
        + "fi\n"
        + "exit 0\n"
    )
    script.write_text(script_text, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    # Conversation model from the real conversation-pipeline
    repo_root = str(gen_dir().parent)
    conversation_pipeline = load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    probe_ledger = tmp_path / "ledger_probe"
    probe_ledger.mkdir()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conv = conversation_pipeline.build_conversations(
        [source],
        model=None,
        reserved=["t", "t_2", "t_3"],
        ledger_dir=str(probe_ledger),
        now=now,
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")
    entity_types = list(field(conv_model, "entity_types"))
    ledger = field(conv, "ledger")
    if ledger is not None:
        ledger_model = field(ledger, "model")
        names = {field(e, "name") for e in entity_types}
        for e in field(ledger_model, "entity_types"):
            if field(e, "name") not in names:
                entity_types.append(e)

    # Create tables
    con = duckdb.connect(str(duckdb_path))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + quote_ident(name) + " (id BIGINT)")
        for entity in entity_types:
            cols = []
            for f in field(entity, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + quote_ident(field(entity, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(workspace)])
    out = capsys.readouterr().out

    assert rc == 0, out
    lines = out.splitlines()
    assert len(lines) >= 4, out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), out
    assert lines[3].startswith("Model: 18 entities, "), out

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT count(*) FROM main." + quote_ident(name)).fetchone()[0]
            assert count == 1, name
        cur = con.execute("SELECT * FROM main.message")
        rows = cur.fetchall()
        col_names = [d[0] for d in cur.description]
    finally:
        con.close()

    assert len(rows) == 1, rows
    row = rows[0]
    if "text" in col_names:
        assert row[col_names.index("text")] == "We ship Friday."
    else:
        assert "We ship Friday." in list(row)