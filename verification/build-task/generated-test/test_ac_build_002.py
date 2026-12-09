# hotdocs-criterion: sha256:8c0e09427e181fd18055aec0f0a15c30ca0a92fae4e6fd435919c4d696fdf070
import os
import stat

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script_path = tmp_path / "fake_dmt"
    text = (
        "#!/bin/sh\n"
        + "echo \"$1\" >> " + repr(str(log_path)) + "\n"
        + "if [ \"$1\" = \"test\" ]; then\n"
        + "  echo " + repr("Tests: 1 passed, 0 failed, 0 errored") + "\n"
        + "fi\n"
        + "exit 0\n"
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

    db_path = tmp_path / "out.duckdb"
    toml_text = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(db_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    dmt_path, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(dmt_path))

    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            'CREATE TABLE main."events" ("events_key" BIGINT, "what" VARCHAR, "who" VARCHAR)'
        )
    finally:
        con.close()

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    code = build_task.main(
        ["build", "--workspace", str(workspace)], repo_root=str(repo_root)
    )
    assert code == 0

    assert log_path.is_file()

    con = duckdb.connect(str(db_path))
    try:
        events = con.execute(
            'SELECT "events_key", "what", "who" FROM main."events" ORDER BY "events_key"'
        ).fetchall()
        prov = con.execute(
            'SELECT "entity", "entity_key", "field", "source_id", "location", "quote", "confidence" '
            'FROM main."factpull_provenance"'
        ).fetchall()
    finally:
        con.close()

    assert [tuple(r) for r in events] == [(1, "open", "Ada"), (2, "close", None)]

    assert len(prov) == 3
    matching = [
        r for r in prov
        if r[0] == "events"
        and r[1] == "1"
        and r[2] == "who"
        and r[3] == "sources/events.csv"
        and r[4] == "row 1, column who"
        and r[5] == "Ada"
        and float(r[6]) == 1.0
    ]
    assert len(matching) == 1, prov