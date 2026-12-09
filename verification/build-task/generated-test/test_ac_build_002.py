# hotdocs-criterion: sha256:b28109a9acbcf4d5437af0c5dcab462577e67c264b447732e0a6e376138842f9
import os
import stat

import duckdb

import build_task


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    script_path = tmp_path / "fake_dmt.sh"
    text = (
        "#!/bin/sh\n"
        + "echo \"$1\" >> " + repr(log_path) + "\n"
        + "if [ \"$1\" = \"test\" ]; then\n"
        + "  echo " + repr("Tests: 1 passed, 0 failed, 0 errored") + "\n"
        + "fi\n"
        + "exit 0\n"
    )
    script_path.write_text(text, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def test_ac_build_002_rows_and_provenance(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "events.csv").write_bytes(b"what,who\nopen,Ada\nclose,\n")

    duckdb_path = str(tmp_path / "out.duckdb")
    toml_text = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    dmt_path, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)

    con = duckdb.connect(duckdb_path)
    try:
        con.execute(
            'CREATE TABLE main.events (events_key BIGINT, what VARCHAR, who VARCHAR)'
        )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(workspace)])
    assert rc == 0

    with open(log_path, encoding="utf-8") as fh:
        logged = [line.strip() for line in fh if line.strip()]
    assert "apply" in logged
    assert "test" in logged

    con = duckdb.connect(duckdb_path)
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
    matches = [tuple(r) for r in prov if tuple(r)[:6] == expected[:6]]
    assert len(matches) == 1
    assert float(matches[0][6]) == 1.0