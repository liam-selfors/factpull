# hotdocs-criterion: sha256:71d6499a836da8096564f592ec05b863ad8c6e515268f84a071e058e65e4191f
import hashlib
import importlib.util
import json
import os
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


def _duck_type(logical):
    t = logical.strip()
    low = t.lower()
    if low == "string" or low.startswith("string("):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low == "boolean":
        return "BOOLEAN"
    if low == "date":
        return "DATE"
    if low == "timestamp":
        return "TIMESTAMP"
    if low == "float64":
        return "DOUBLE"
    if low == "float32":
        return "REAL"
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_006_tables_and_conversation_build(tmp_path, monkeypatch, capsys):
    repo_root = str(_gen_dir().parent)

    w = tmp_path / "w"
    sources = w / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (sources / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(vtt_text.encode("utf-8"))

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake dmt
    log_path = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    script = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + chr(10))\n"
        + "if arg == " + repr("test") + ":\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    dmt_path.write_text(script, encoding="utf-8")
    os.chmod(str(dmt_path), 0o755)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Conversation model from the real pipeline
    cp = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path.resolve()),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    model_ledger = tmp_path / "model_ledger"
    model_ledger.mkdir()
    conv = cp.build_conversations(
        [source],
        model=None,
        ledger_dir=str(model_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")
    conv_entities = list(field(conv_model, "entity_types"))
    assert conv_entities

    # Create the expected tables in the DuckDB file
    con = duckdb.connect(str(duckdb_path))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _quote(name) + " (id BIGINT)")
        for entity in conv_entities:
            ename = field(entity, "name")
            cols = []
            for f in field(entity, "fields"):
                cols.append(_quote(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote(ename) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out, err = capsys.readouterr()

    assert rc == 0, "stdout:\n" + out + "\nstderr:\n" + err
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
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "We ship Friday."