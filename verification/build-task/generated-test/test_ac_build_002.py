# hotdocs-criterion: sha256:65efbace94bbe227035095b48bdb1a6390272c091131acab691318040d33bcce
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script_path = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path


def test_ac_build_002_rows_and_provenance(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "events.csv").write_bytes(b"what,who\nopen,Ada\nclose,\n")

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    dmt_path, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(dmt_path))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute(
            'CREATE TABLE main.events ("events_key" BIGINT, "what" VARCHAR, "who" VARCHAR)'
        )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(workspace)])
    assert rc == 0

    assert log_path.is_file()

    con = duckdb.connect(str(duckdb_path))
    try:
        rows = con.execute(
            'SELECT "events_key", "what", "who" FROM main.events ORDER BY "events_key"'
        ).fetchall()
        prov = con.execute(
            'SELECT "entity", "entity_key", "field", "source_id", "location", '
            '"quote", "confidence" FROM main.factpull_provenance'
        ).fetchall()
    finally:
        con.close()

    assert [tuple(r) for r in rows] == [(1, "open", "Ada"), (2, "close", None)]

    assert len(prov) == 3
    expected = (
        "events",
        "1",
        "who",
        "sources/events.csv",
        "row 1, column who",
        "Ada",
    )
    matches = [
        r for r in prov
        if tuple(r[:6]) == expected and float(r[6]) == 1.0
    ]
    assert len(matches) == 1, prov