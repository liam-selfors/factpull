# hotdocs-criterion: sha256:b187bfa311add8f5127860f51cf1b5c5d639b89b4cd4ae88f7da0f182a65b9b2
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


def gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    gen = gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def duck_type(logical):
    t = logical.strip()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def qi(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    repo_root = str(gen_dir().parent)

    w = tmp_path / "ws"
    sources = w / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "sub1" / "t.csv").write_text("id\n2\n", encoding="utf-8")
    (sources / "sub2" / "t.csv").write_text("id\n3\n", encoding="utf-8")
    vtt = sources / "standup.vtt"
    vtt.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )

    db_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n[output]\n"
        + "duckdb_path = " + json.dumps(str(db_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake dmt
    log_path = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    script = (
        "#!/bin/sh\n"
        + "echo \"$1\" >> " + "'" + str(log_path).replace("'", "'\\''") + "'" + "\n"
        + "if [ \"$1\" = \"test\" ]; then\n"
        + "  echo 'Tests: 1 passed, 0 failed, 0 errored'\n"
        + "fi\n"
        + "exit 0\n"
    )
    dmt_path.write_text(script, encoding="utf-8")
    dmt_path.chmod(dmt_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Conversation model from the real pipeline
    cp = load_dependency("conversation-pipeline")
    src = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        path=str(vtt.resolve()),
        media_type="text/vtt",
        kind="text",
        content_hash="0" * 64,
        meta={},
    )
    conv = cp.build_conversations(
        [src], model=None, reserved=["t", "t_2", "t_3"], repo_root=repo_root
    )
    conv_model = field(conv, "model")
    conv_entities = field(conv_model, "entity_types")

    con = duckdb.connect(str(db_path))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + qi(name) + " (id BIGINT)")
        for ent in conv_entities:
            cols = []
            for f in field(ent, "fields"):
                cols.append(qi(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + qi(field(ent, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out = capsys.readouterr().out

    assert rc == 0, out
    lines = out.splitlines()
    assert len(lines) >= 3, out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), out
    assert lines[2].startswith("Model: 10 entities, "), out

    con = duckdb.connect(str(db_path))
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT count(*) FROM main." + qi(name)).fetchone()[0]
            assert count == 1, name
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
        assert len(rows) == 1
        assert rows[0][0] == "We ship Friday."
    finally:
        con.close()