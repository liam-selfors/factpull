# hotdocs-criterion: sha256:1f7e472613be53e74c8f83453c8568d83a32eb55e4779b5fe02e3eea4a5a2fe4
import hashlib
import importlib.util
import os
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
    return load_module(str(path), module_name)


def _duck_type(logical):
    t = logical.strip()
    base = t.split("(")[0].strip().lower()
    if base == "string":
        return "VARCHAR"
    if base == "bigint":
        return "BIGINT"
    if base == "decimal":
        return "DECIMAL" + t[len("decimal"):]
    if base == "timestamp_tz":
        return "TIMESTAMPTZ"
    if base == "integer":
        return "INTEGER"
    if base == "smallint":
        return "SMALLINT"
    if base == "boolean":
        return "BOOLEAN"
    if base == "date":
        return "DATE"
    if base == "timestamp":
        return "TIMESTAMP"
    if base == "float64":
        return "DOUBLE"
    if base == "float32":
        return "REAL"
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    sources = w / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (sources / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_bytes = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(vtt_bytes)

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake dmt.
    log_path = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    script = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "with open(" + repr(str(log_path)) + ", 'a') as f:\n"
        + "    f.write(sys.argv[1] + '\\n')\n"
        + "if sys.argv[1] == " + repr("test") + ":\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    dmt_path.write_text(script, encoding="utf-8")
    os.chmod(str(dmt_path), 0o755)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Conversation model from the real conversation-pipeline.
    conv = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "fresh-ledger"
    ledger_dir.mkdir()
    built = conv.build_conversations(
        [source],
        model=None,
        reserved=["t", "t_2", "t_3"],
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
        repo_root=str(_gen_dir().parent),
    )
    conv_model = field(built, "model")

    con = duckdb.connect(str(duckdb_path))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _quote(name) + " (" + _quote("id") + " BIGINT)")
        for entity in field(conv_model, "entity_types"):
            cols = []
            for f in field(entity, "fields"):
                cols.append(_quote(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote(field(entity, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out

    assert rc == 0, out
    lines = out.splitlines()
    assert len(lines) >= 4, out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), out
    assert lines[3].startswith("Model: 20 entities, "), out

    con = duckdb.connect(str(duckdb_path))
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT count(*) FROM main." + _quote(name)).fetchone()[0]
            assert count == 1, name
        rows = con.execute("SELECT " + _quote("text") + " FROM main." + _quote("message")).fetchall()
        assert rows == [("We ship Friday.",)]
    finally:
        con.close()