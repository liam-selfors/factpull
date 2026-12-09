# hotdocs-criterion: sha256:a1e2c35ba4977ed9ed897234bbeb092259bb02638cef03bd979adcc00320a32b
import importlib.util
import os
import stat
import sys
import types as pytypes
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


def duck_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t.startswith("decimal"):
        return logical.strip().upper()
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    return "VARCHAR"


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_conversation_pipeline(gen):
    base = gen / "conversation-pipeline"
    path = base / "conversation_pipeline.py"
    if not path.is_file():
        path = base / "conversation_pipeline" / "__init__.py"
    existing = sys.modules.get("conversation_pipeline")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "conversation_pipeline")


def test_ac_build_006_mixed_tables_and_transcript(tmp_path, monkeypatch, capsys):
    gen = _gen_dir()
    repo_root = str(gen.parent)

    w = tmp_path / "w"
    sources = w / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "sub1" / "t.csv").write_text("id\n2\n", encoding="utf-8")
    (sources / "sub2" / "t.csv").write_text("id\n3\n", encoding="utf-8")
    vtt_text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    (sources / "standup.vtt").write_text(vtt_text, encoding="utf-8")

    db_path = str(tmp_path / "out.duckdb")
    toml = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(db_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake dmt
    log_path = str(tmp_path / "dmt.log")
    dmt_src = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "with open(" + repr(log_path) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write((sys.argv[1] if len(sys.argv) > 1 else '') + '\\n')\n"
        + "if len(sys.argv) > 1 and sys.argv[1] == " + repr("test") + ":\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    dmt_path = tmp_path / "fake_dmt"
    dmt_path.write_text(dmt_src, encoding="utf-8")
    os.chmod(str(dmt_path), os.stat(str(dmt_path)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Conversation model from the real pipeline, model None
    cp = _load_conversation_pipeline(gen)
    vtt_source = pytypes.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str((sources / "standup.vtt").resolve()),
        content_hash="0" * 64,
        media_type="text/vtt",
        meta={},
    )
    conv = cp.build_conversations(
        [vtt_source],
        model=None,
        cache_dir=str(w / ".factpull" / "llm"),
        max_chars=6000,
        min_confidence=0.5,
        reserved=["t", "t_2", "t_3"],
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")
    conv_entities = list(field(conv_model, "entity_types"))

    con = duckdb.connect(db_path)
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute('CREATE TABLE main."' + name + '" ("id" BIGINT)')
        for ent in conv_entities:
            cols = []
            for f in field(ent, "fields"):
                cols.append('"' + field(f, "name") + '" ' + duck_type(field(f, "type")))
            con.execute(
                'CREATE TABLE main."' + field(ent, "name") + '" (' + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert rc == 0, captured.out + "\n" + captured.err
    lines = captured.out.splitlines()
    assert len(lines) >= 3, captured.out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), lines
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), lines
    assert lines[2].startswith("Model: 10 entities, "), lines

    con = duckdb.connect(db_path)
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute('SELECT count(*) FROM main."' + name + '"').fetchone()[0]
            assert count == 1, name
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "We ship Friday."