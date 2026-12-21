# hotdocs-criterion: sha256:447f5233cd3d385dca3cf1ba4381f8f6bc37e2cf882b08dd7ec42ed10c0fff91
import os
import stat

import duckdb

import build_task


LOG_TEXT = (
    "2001-03-30 09:14:02 INFO deal D-101 approved\n"
    "2001-03-30 09:14:03 ERROR pricing failed\n"
    "  at quote()\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt_calls.log"
    script_path = tmp_path / "fake_dmt.sh"
    script = (
        "#!/bin/sh\n"
        + "echo \"$1\" >> " + "'" + str(log_path) + "'" + "\n"
        + "if [ \"$1\" = \"test\" ]; then\n"
        + "  echo " + "'" + "Tests: 1 passed, 0 failed, 0 errored" + "'" + "\n"
        + "fi\n"
        + "exit 0\n"
    )
    script_path.write_text(script, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path


def make_workspace(tmp_path):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "desk.log").write_bytes(LOG_TEXT.encode("utf-8"))
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = \"factpull.duckdb\"\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


def test_ac_build_012_log_source_rows_and_line_field_provenance(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path)
    script_path, dmt_log = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script_path))

    db_path = w / "factpull.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            "CREATE TABLE main.desk (desk_key BIGINT, log_line INTEGER, "
            "time TIMESTAMP, level VARCHAR, message VARCHAR)"
        )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out

    assert rc == 0
    lines = out.splitlines()
    assert lines, "no stdout"
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    # the fake dmt ran
    assert dmt_log.is_file()

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT desk_key, log_line, level, message FROM main.desk ORDER BY desk_key"
        ).fetchall()
        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance "
            "WHERE entity = 'desk' AND entity_key = '2' AND field = 'message'"
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2
    second = rows[1]
    assert second[1] == 2
    assert second[2] == "ERROR"
    assert second[3] == "pricing failed\n  at quote()"

    expected = (
        "desk",
        "2",
        "message",
        "sources/desk.log",
        "line 2, field message",
        "pricing failed\n  at quote()",
        1.0,
    )
    assert expected in [tuple(r) for r in prov]