# hotdocs-criterion: sha256:a19475a19a2e418ff8d9da0b9b66955ba472db07a3cc2e2f5cf395a58e109295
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
    candidates = []
    cwd_gen = Path(os.getcwd()) / "gen" / slug
    if cwd_gen.is_dir():
        candidates.append(cwd_gen)
    candidates.append(_gen_dir() / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return load_module(str(flat), module_name)
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return load_module(str(pkg), module_name)
    raise AssertionError("dependency not found: " + slug)


def _duckdb_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t.startswith("decimal"):
        return logical.strip().upper()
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
        return "FLOAT"
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_006_tables_and_conversation(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "sub1" / "t.csv").write_text("id\n2\n", encoding="utf-8")
    (sources / "sub2" / "t.csv").write_text("id\n3\n", encoding="utf-8")
    vtt_text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt_path = sources / "standup.vtt"
    vtt_path.write_text(vtt_text, encoding="utf-8")

    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake dmt
    log_path = str(tmp_path / "dmt.log")
    dmt_path = tmp_path / "fake_dmt"
    script = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(log_path) + ", 'a') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'test':\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    dmt_path.write_text(script, encoding="utf-8")
    dmt_path.chmod(dmt_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Conversation model, built the way the build would build it
    conversation_pipeline = _load_dependency("conversation-pipeline")
    content_hash = hashlib.sha256(vtt_path.read_bytes()).hexdigest()
    vtt_source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=content_hash,
        media_type="text/vtt",
        meta={},
    )
    probe_ledger = tmp_path / "probe_ledger"
    probe_ledger.mkdir()
    tables_arg = [
        {"source_id": "sources/sub1/t.csv", "entity": "t", "columns": ["id"], "rows": [["2"]]},
        {"source_id": "sources/sub2/t.csv", "entity": "t_2", "columns": ["id"], "rows": [["3"]]},
        {"source_id": "sources/t.csv", "entity": "t_3", "columns": ["id"], "rows": [["1"]]},
    ]
    conv = conversation_pipeline.build_conversations(
        [vtt_source],
        model=None,
        cache_dir=str(tmp_path / "probe_llm"),
        max_chars=6000,
        min_confidence=0.5,
        reserved=["t", "t_2", "t_3"],
        passes=2,
        ledger_dir=str(probe_ledger),
        now="2026-01-01T00:00:00Z",
        tables=tables_arg,
        repo_root=str(_gen_dir().parent),
    )
    conv_model = field(conv, "model")

    con = duckdb.connect(duckdb_path)
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE " + _quote(name) + " (id BIGINT)")
        for entity in field(conv_model, "entity_types"):
            cols = []
            for f in field(entity, "fields"):
                cols.append(_quote(field(f, "name")) + " " + _duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS " + _quote(field(entity, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert rc == 0, captured.out + "\n" + captured.err
    lines = captured.out.splitlines()
    assert len(lines) >= 4, captured.out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), lines[0]
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), lines[1]
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), lines[2]
    assert lines[3].startswith("Model: 20 entities, "), lines[3]

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT count(*) FROM main." + _quote(name)).fetchone()[0]
            assert count == 1, name
        cur = con.execute("SELECT * FROM main." + _quote("message"))
        rows = cur.fetchall()
        col_names = [d[0] for d in cur.description]
    finally:
        con.close()

    assert len(rows) == 1, rows
    if "text" in col_names:
        assert rows[0][col_names.index("text")] == "We ship Friday."
    else:
        assert "We ship Friday." in rows[0]