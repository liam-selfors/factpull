# hotdocs-criterion: sha256:e0472f82a1068d4f6aaa8186766437d18a64db55b4a24f6cfaeba8217f037629
import hashlib
import importlib.util
import os
import re
import stat
import sys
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
    local = Path(".").resolve() / "gen" / slug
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
        if Path(existing.__file__).resolve() == Path(path).resolve():
            return existing
    return load_module(str(path), module_name)


def _duckdb_type(logical):
    t = logical.strip().lower()
    if t == "string" or t.startswith("string("):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    m = re.match(r"^decimal\((\d+),\s*(\d+)\)$", t)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t == "timestamp":
        return "TIMESTAMP"
    if t in ("float64", "double"):
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (sources / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_bytes = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(vtt_bytes)

    db_path = tmp_path / "out.duckdb"
    toml_text = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n[output]\n"
        + "duckdb_path = " + repr(str(db_path)) + "\n"
    )
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake dmt
    log_path = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    script = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'test':\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    dmt_path.write_text(script, encoding="utf-8")
    dmt_path.chmod(dmt_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # The conversation model, as build_conversations returns it for standup.vtt
    conversation_pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "fresh_ledger"
    ledger_dir.mkdir()
    cache_dir = tmp_path / "fresh_cache"
    cache_dir.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model=None,
        cache_dir=str(cache_dir),
        reserved=["t", "t_2", "t_3"],
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
        tables=[
            {"source_id": "sources/sub1/t.csv", "entity": "t", "columns": ["id"], "rows": [["2"]]},
            {"source_id": "sources/sub2/t.csv", "entity": "t_2", "columns": ["id"], "rows": [["3"]]},
            {"source_id": "sources/t.csv", "entity": "t_3", "columns": ["id"], "rows": [["1"]]},
        ],
    )
    conv_model = field(conv, "model")
    entity_types = field(conv_model, "entity_types")

    con = duckdb.connect(str(db_path))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _quote(name) + " (id BIGINT)")
        for et in entity_types:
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
    rc = build_task.main(["build", "--workspace", str(ws)])
    out = capsys.readouterr().out

    assert rc == 0, out
    lines = out.splitlines()
    assert len(lines) >= 4, out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), out
    assert lines[3].startswith("Model: 20 entities, "), out

    con = duckdb.connect(str(db_path))
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT count(*) FROM main." + _quote(name)).fetchone()[0]
            assert count == 1, name
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
        assert rows == [("We ship Friday.",)]
    finally:
        con.close()