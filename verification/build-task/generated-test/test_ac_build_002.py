# hotdocs-criterion: sha256:c1e5404b04df80bc1f6f9ee346dcb0822dd68aa1c606a668d674cf0794a314a4
import os
import stat
import sys

import pytest

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt_calls.log"
    script_path = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write((sys.argv[1] if len(sys.argv) > 1 else '') + '\\n')\n"
        "if len(sys.argv) > 1 and sys.argv[1] == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path


def test_ac_build_002_rows_and_provenance_loaded(tmp_path, monkeypatch):
    duckdb = pytest.importorskip("duckdb")

    workspace = tmp_path / "ws"
    sources_dir = workspace / "sources"
    sources_dir.mkdir(parents=True)
    with open(sources_dir / "events.csv", "w", encoding="utf-8", newline="") as f:
        f.write("what,who\nopen,Ada\nclose,\n")

    db_path = tmp_path / "out.duckdb"
    toml_text = (
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(db_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    script_path, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script_path))

    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            'CREATE TABLE main.events (events_key BIGINT, what VARCHAR, who VARCHAR)'
        )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(workspace)])
    assert rc == 0

    con = duckdb.connect(str(db_path))
    try:
        rows = con.execute(
            'SELECT events_key, what, who FROM main.events ORDER BY events_key'
        ).fetchall()
        prov = con.execute(
            'SELECT entity, entity_key, field, source_id, location, quote, confidence '
            'FROM main.factpull_provenance'
        ).fetchall()
    finally:
        con.close()

    assert rows == [(1, "open", "Ada"), (2, "close", None)]

    assert len(prov) == 3
    expected = (
        "events",
        "1",
        "who",
        "sources/events.csv",
        "row 1, column who",
        "Ada",
        1.0,
    )
    matching = [tuple(r) for r in prov if tuple(r) == expected]
    assert len(matching) == 1, prov