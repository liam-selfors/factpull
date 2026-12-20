# hotdocs-criterion: sha256:6f882e482893fcc6773857215328f7c16344546e77c87b4a06ad40a4856742ab
import os
import stat

import duckdb

import build_task


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    text = (
        "#!/bin/sh\n"
        + "echo \"$1\" >> " + repr(str(log_path)) + "\n"
        + "if [ \"$1\" = \"test\" ]; then\n"
        + "  echo 'Tests: 1 passed, 0 failed, 0 errored'\n"
        + "fi\n"
        + "exit 0\n"
    )
    script.write_text(text, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def test_ac_build_002_rows_and_provenance_from_csv(tmp_path, monkeypatch):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "events.csv").write_bytes(b"what,who\nopen,Ada\nclose,\n")

    duckdb_path = tmp_path / "out.duckdb"
    project_dir = tmp_path / "model"
    toml = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n"
        + "[output]\n"
        + "project_dir = " + repr(project_dir.as_posix()) + "\n"
        + "target = " + repr("duckdb") + "\n"
        + "duckdb_path = " + repr(duckdb_path.as_posix()) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    fake_dmt, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(fake_dmt))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute(
            'CREATE TABLE main.events (events_key BIGINT, what VARCHAR, who VARCHAR)'
        )
    finally:
        con.close()

    code = build_task.main(["build", "--workspace", str(workspace)])
    assert code == 0

    # the fake dmt ran
    assert log_path.is_file()
    assert "test" in log_path.read_text(encoding="utf-8").split()

    con = duckdb.connect(str(duckdb_path))
    try:
        events = con.execute(
            "SELECT events_key, what, who FROM main.events ORDER BY events_key"
        ).fetchall()
        prov = con.execute(
            'SELECT entity, entity_key, field, source_id, location, quote, confidence '
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert sorted(events, key=lambda r: r[0]) == [(1, "open", "Ada"), (2, "close", None)]
    assert len(events) == 2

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
    matching = [row for row in prov if tuple(row) == expected]
    assert len(matching) == 1, prov