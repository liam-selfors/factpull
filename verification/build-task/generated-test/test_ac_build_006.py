# hotdocs-criterion: sha256:d885c49cb86fa5aa31754ef8ac01f7426426080239e760f6c327eeb60742e709
import hashlib
import importlib.util
import os
import stat
import sys
import types
from datetime import datetime, timezone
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


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _dep_root(slug):
    cwd = Path.cwd()
    if (cwd / "gen" / slug).is_dir():
        return cwd
    return _gen_dir().parent


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _dep_root(slug) / "gen" / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _duck_type(logical):
    t = logical.strip().lower()
    base = t.split("(")[0]
    if base == "string":
        return "VARCHAR"
    if base == "bigint":
        return "BIGINT"
    if base == "integer":
        return "INTEGER"
    if base == "smallint":
        return "SMALLINT"
    if base == "decimal":
        return "DECIMAL" + t[len("decimal"):].upper()
    if base == "timestamp_tz":
        return "TIMESTAMPTZ"
    if base == "timestamp":
        return "TIMESTAMP"
    if base == "date":
        return "DATE"
    if base == "boolean":
        return "BOOLEAN"
    if base == "float64":
        return "DOUBLE"
    if base == "float32":
        return "REAL"
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_006_tables_and_conversation(tmp_path, monkeypatch, capsys):
    ws = tmp_path / "ws"
    src = ws / "sources"
    (src / "sub1").mkdir(parents=True)
    (src / "sub2").mkdir(parents=True)
    (src / "t.csv").write_bytes(b"id\n1\n")
    (src / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (src / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_bytes = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    (src / "standup.vtt").write_bytes(vtt_bytes)

    db_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(db_path)) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    script = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    dmt_path = tmp_path / "fake_dmt"
    dmt_path.write_text(script, encoding="utf-8")
    os.chmod(dmt_path, os.stat(dmt_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Build the conversation model the way the build would, to create its tables.
    cp = _load_dep("conversation-pipeline")
    vtt_source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(src / "standup.vtt"),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "fresh_ledger"
    ledger_dir.mkdir()
    cache_dir = tmp_path / "fresh_cache"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    tables = [
        {"source_id": "sources/sub1/t.csv", "entity": "t", "columns": ["id"], "rows": [["2"]]},
        {"source_id": "sources/sub2/t.csv", "entity": "t_2", "columns": ["id"], "rows": [["3"]]},
        {"source_id": "sources/t.csv", "entity": "t_3", "columns": ["id"], "rows": [["1"]]},
    ]
    conv = cp.build_conversations(
        [vtt_source],
        model=None,
        cache_dir=str(cache_dir),
        max_chars=6000,
        min_confidence=0.5,
        reserved=["t", "t_2", "t_3"],
        passes=2,
        ledger_dir=str(ledger_dir),
        now=now,
        tables=tables,
        repo_root=str(_dep_root("conversation-pipeline")),
    )
    conv_model = field(conv, "model")
    entity_types = list(field(conv_model, "entity_types"))
    entity_names = [field(et, "name") for et in entity_types]
    assert "message" in entity_names

    message_fields = []
    con = duckdb.connect(str(db_path))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _quote(name) + " (id BIGINT)")
        for et in entity_types:
            name = field(et, "name")
            cols = []
            for f in field(et, "fields"):
                fname = field(f, "name")
                if name == "message":
                    message_fields.append(fname)
                cols.append(_quote(fname) + " " + _duck_type(field(f, "type")))
            con.execute("CREATE TABLE main." + _quote(name) + " (" + ", ".join(cols) + ")")
    finally:
        con.close()
    assert "text" in message_fields

    rc = build_task.main(["build", "--workspace", str(ws)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    lines = captured.out.splitlines()
    assert len(lines) >= 4, captured.out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), captured.out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), captured.out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), captured.out
    assert lines[3].startswith("Model: 20 entities, "), captured.out

    con = duckdb.connect(str(db_path))
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT count(*) FROM main." + _quote(name)).fetchone()[0]
            assert count == 1, name
        rows = con.execute("SELECT " + _quote("text") + " FROM main." + _quote("message")).fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "We ship Friday."