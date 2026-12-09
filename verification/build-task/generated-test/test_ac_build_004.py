# hotdocs-criterion: sha256:60a9b784963c120170f7f35c1c1f6a83cf81764143c80ac5af1a4c67d342d18a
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


def tool_gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    gen = tool_gen_dir()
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


def duckdb_type(logical):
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
        return "DECIMAL" + logical.strip()[len("decimal"):]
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
    if t == "json":
        return "VARCHAR"
    return "VARCHAR"


def quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def test_ac_build_004_conversation_only_build(tmp_path, monkeypatch, capsys):
    gen = tool_gen_dir()
    repo_root = str(gen.parent)

    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    vtt = sources / "standup.vtt"
    vtt.write_bytes("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n".encode("utf-8"))

    duckdb_path = tmp_path / "factpull.duckdb"
    toml_text = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    script = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == " + repr("test") + ":\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    dmt_path.write_text(script, encoding="utf-8")
    dmt_path.chmod(dmt_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Build the conversation model for the same source with model None,
    # and create every table it names in the DuckDB file.
    conversation_pipeline = load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt.resolve()),
        content_hash="0" * 64,
        media_type="text/vtt",
        meta={},
    )
    assert conversation_pipeline.is_conversation_source(source)
    conv = conversation_pipeline.build_conversations(
        [source], model=None, reserved=[], repo_root=repo_root
    )
    conv_model = field(conv, "model")
    entity_types = field(conv_model, "entity_types")
    assert entity_types

    con = duckdb.connect(str(duckdb_path))
    try:
        for et in entity_types:
            cols = []
            for fld in field(et, "fields"):
                cols.append(quote_ident(field(fld, "name")) + " " + duckdb_type(field(fld, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + quote_ident(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    lines = captured.out.splitlines()
    assert len(lines) >= 3, captured.out
    assert lines[0] == "Read 0 table(s) from 0 source(s); skipped 0 source(s) of other kinds"
    assert lines[1] == "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    assert lines[2].startswith("Model: 7 entities, 8 relationships -> "), lines[2]

    con = duckdb.connect(str(duckdb_path))
    try:
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "We ship Friday."

    log_lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert log_lines == ["compile", "plan", "apply", "test"]