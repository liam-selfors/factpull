# hotdocs-criterion: sha256:a28ded0cad33412f8b439d2d803579b32def8b463b0600f5afed77dd7a070ace
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0errored".replace("0errored", "0 errored")) + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    mode = os.stat(script).st_mode
    os.chmod(script, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_002_rows_and_provenance(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    db_path = tmp_path / "out.duckdb"
    toml_text = (
        "[output]\n"
        "duckdb_path = " + '"' + db_path.as_posix() + '"' + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")
    (sources / "events.csv").write_bytes(b"what,who\nopen,Ada\nclose,\n")

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            'CREATE TABLE main.events ("events_key" BIGINT, "what" VARCHAR, "who" VARCHAR)'
        )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(workspace)])
    assert rc == 0

    con = duckdb.connect(str(db_path))
    try:
        rows = con.execute(
            'SELECT "events_key", "what", "who" FROM main.events ORDER BY "events_key"'
        ).fetchall()
        prov = con.execute(
            'SELECT "entity", "entity_key", "field", "source_id", "location", "quote", "confidence" '
            "FROM main.factpull_provenance"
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
        1.0,
    )
    matches = [tuple(r) for r in prov if tuple(r) == expected]
    assert len(matches) == 1, prov