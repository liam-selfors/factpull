# hotdocs-criterion: sha256:0e3d87c6fa8a29776245df16b09035e29ee7d699a364df9ed72ebed438dfea6c
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def test_ac_build_002_rows_and_provenance(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    (workspace / "sources" / "events.csv").write_bytes(
        "what,who\nopen,Ada\nclose,\n".encode("utf-8")
    )

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)).replace("'", "\"") + "\n"
    )
    # Use a TOML literal string to avoid escape issues in the path.
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = '" + str(duckdb_path) + "'\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    fake_dmt, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute(
            "CREATE TABLE main.events (events_key BIGINT, what VARCHAR, who VARCHAR)"
        )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(workspace)])
    assert rc == 0

    assert log_path.is_file()

    con = duckdb.connect(str(duckdb_path))
    try:
        events = con.execute(
            "SELECT events_key, what, who FROM main.events ORDER BY events_key"
        ).fetchall()
        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert [tuple(r) for r in events] == [(1, "open", "Ada"), (2, "close", None)]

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
    matches = [tuple(r) for r in prov if tuple(r) == expected]
    assert len(matches) == 1, prov