# hotdocs-criterion: sha256:11837eb6298a38252e9e27ae52f3d39f6226bc7727013157b29d99b7d52007a2
import os
import stat

import duckdb

import build_task


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script_path = tmp_path / "fake_dmt.sh"
    text = (
        "#!/bin/sh\n"
        "echo \"$1\" >> " + repr(str(log_path)) + "\n"
        "if [ \"$1\" = \"test\" ]; then\n"
        "  echo 'Tests: 1 passed, 0 failed, 0 errored'\n"
        "fi\n"
        "exit 0\n"
    )
    script_path.write_text(text, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path


def test_ac_build_002_rows_and_provenance(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "events.csv").write_bytes(b"what,who\nopen,Ada\nclose,\n")

    db_path = tmp_path / "factpull.duckdb"
    project_dir = tmp_path / "model"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(db_path)) + "\n"
        "project_dir = " + repr(str(project_dir)) + "\n"
        "target = \"duckdb\"\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    dmt_path, dmt_log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            "CREATE TABLE main.events (events_key BIGINT, what VARCHAR, who VARCHAR)"
        )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(workspace)])
    assert rc == 0

    assert dmt_log.is_file()

    con = duckdb.connect(str(db_path))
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

    assert events == [(1, "open", "Ada"), (2, "close", None)]

    assert len(prov) == 3
    expected = ("events", "1", "who", "sources/events.csv", "line 2, column who", "Ada", 1.0)
    matching = [row for row in prov if tuple(row) == expected]
    assert len(matching) == 1, prov