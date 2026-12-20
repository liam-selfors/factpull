# hotdocs-criterion: sha256:4a713dac83389c62d261e0c545bdafc02dd4be972025602c5189f3a3f83720bd
import json
import os
import stat
import sys

import duckdb

import build_task


def write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script_path = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write((sys.argv[1] if len(sys.argv) > 1 else '') + '\\n')\n"
        "if len(sys.argv) > 1 and sys.argv[1] == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path


def make_workspace(tmp_path, duckdb_path):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "events.csv").write_bytes(b"what,who\nopen,Ada\nclose,\n")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "project_dir = " + json.dumps(str(tmp_path / "model")) + "\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


def test_ac_build_002_rows_and_provenance(tmp_path, monkeypatch):
    duckdb_path = tmp_path / "out.duckdb"
    w = make_workspace(tmp_path, duckdb_path)
    dmt_path, log_path = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute(
            'CREATE TABLE main.events (events_key BIGINT, what VARCHAR, who VARCHAR)'
        )
    finally:
        con.close()

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    code = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    assert code == 0

    assert log_path.is_file()

    con = duckdb.connect(str(duckdb_path))
    try:
        events = con.execute(
            'SELECT events_key, what, who FROM main.events ORDER BY events_key'
        ).fetchall()
        prov = con.execute(
            'SELECT entity, entity_key, field, source_id, location, quote, confidence '
            'FROM main.factpull_provenance'
        ).fetchall()
    finally:
        con.close()

    assert events == [(1, "open", "Ada"), (2, "close", None)]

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
    matches = [row for row in prov if tuple(row) == expected]
    assert len(matches) == 1, prov