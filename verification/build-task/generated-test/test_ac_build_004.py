# hotdocs-criterion: sha256:eaf4dfc2f563d37d0f309fd19adf154b69241274422a33f4b9a5c0bb2d0dd9ea
import hashlib
import importlib.util
import os
import stat
import sys
import types
from pathlib import Path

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
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _duckdb_type(logical):
    t = logical.strip().lower()
    if t.startswith("decimal"):
        return t.upper()
    base = t.split("(")[0]
    mapping = {
        "string": "VARCHAR",
        "bigint": "BIGINT",
        "timestamp_tz": "TIMESTAMPTZ",
        "integer": "INTEGER",
        "smallint": "SMALLINT",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "timestamp": "TIMESTAMP",
        "float32": "REAL",
        "float64": "DOUBLE",
        "json": "VARCHAR",
    }
    return mapping.get(base, "VARCHAR")


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def test_ac_build_004_conversation_only_build(tmp_path, monkeypatch, capsys):
    import duckdb

    workspace = tmp_path / "ws"
    sources_dir = workspace / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_bytes = VTT_TEXT.encode("utf-8")
    vtt_path.write_bytes(vtt_bytes)

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[model]\n"
        + "provider = " + repr("none").replace("'", '"') + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    script = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(str(dmt_log)) + ", 'a', encoding='utf-8') as fh:\n"
        + "    fh.write(arg + '\\n')\n"
        + "if arg == 'test':\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    dmt_path.write_text(script, encoding="utf-8")
    dmt_path.chmod(dmt_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Build the conversation model for the same source, to create its tables
    conversation_pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path.resolve()),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    fresh_ledger = tmp_path / "fixture-ledger"
    fresh_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model=None,
        ledger_dir=str(fresh_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(_gen_dir().parent),
    )
    conv_model = field(conv, "model")

    con = duckdb.connect(str(duckdb_path))
    try:
        for entity in field(conv_model, "entity_types"):
            cols = []
            for f in field(entity, "fields"):
                cols.append(_quote(field(f, "name")) + " " + _duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote(field(entity, "name"))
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
    assert lines[0] == "Read 0 table(s) from 0 source(s); skipped 0 source(s) of other kinds"
    assert lines[1] == (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    )
    assert lines[2] == "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert lines[3].startswith("Model: 17 entities, 15 relationships -> "), lines[3]

    con = duckdb.connect(str(duckdb_path))
    try:
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert rows == [("We ship Friday.",)]

    logged = [ln.strip() for ln in dmt_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
    expected = ["compile", "plan", "apply", "test"]
    positions = []
    start = 0
    for cmd in expected:
        assert cmd in logged[start:], logged
        idx = logged.index(cmd, start)
        positions.append(idx)
        start = idx + 1
    assert positions == sorted(positions)