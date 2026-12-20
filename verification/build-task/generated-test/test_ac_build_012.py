# hotdocs-criterion: sha256:99f8706eb4ac9e1f7560825ce338f58b0cea3e2013e58d5e2669640b8a464b54
import os
import stat
from pathlib import Path

import duckdb

import build_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt_calls.log"
    script = tmp_path / "fake_dmt.sh"
    text = (
        "#!/bin/sh\n"
        + "echo \"$1\" >> " + repr(str(log_path)) + "\n"
        + "if [ \"$1\" = \"test\" ]; then\n"
        + "  echo " + repr("Tests: 1 passed, 0 failed, 0 errored") + "\n"
        + "fi\n"
        + "exit 0\n"
    )
    script.write_text(text, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def test_ac_build_012_log_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"

    (workspace / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )
    (sources / "desk.log").write_bytes(
        (
            "2001-03-30 09:14:02 INFO deal D-101 approved\n"
            "2001-03-30 09:14:03 ERROR pricing failed\n"
            "  at quote()\n"
        ).encode("utf-8")
    )

    script, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute(
            "CREATE TABLE main.desk (desk_key BIGINT, log_line INTEGER, "
            "time TIMESTAMP, level VARCHAR, message VARCHAR)"
        )
    finally:
        con.close()

    code = build_task.main(
        ["build", "--workspace", str(workspace)], repo_root=str(_tool_root())
    )
    captured = capsys.readouterr()

    assert code == 0, captured.err
    lines = captured.out.splitlines()
    assert lines, captured.out
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    # The fake dmt actually ran.
    assert log_path.is_file()
    assert "test" in log_path.read_text(encoding="utf-8").split()

    con = duckdb.connect(str(duckdb_path))
    try:
        rows = con.execute(
            "SELECT log_line, level, message FROM main.desk ORDER BY desk_key"
        ).fetchall()
        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2
    assert rows[1][0] == 2
    assert rows[1][1] == "ERROR"
    assert rows[1][2] == "pricing failed\n  at quote()"

    expected = (
        "desk",
        "2",
        "message",
        "sources/desk.log",
        "line 2, field message",
        "pricing failed\n  at quote()",
        1.0,
    )
    assert expected in [tuple(r) for r in prov], prov