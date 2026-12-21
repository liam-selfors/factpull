# hotdocs-criterion: sha256:d7fea18d88fd212bda60a4f9b596f3b14c6dab33e09ecd590472c2dc57bc8f8b
import os
import stat
import sys

import duckdb

import build_task


LOG_TEXT = (
    "2001-03-30 09:14:02 INFO deal D-101 approved\n"
    "2001-03-30 09:14:03 ERROR pricing failed\n"
    "  at quote()\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt_calls.log"
    script_path = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path


def test_ac_build_012_log_source_rows_and_line_field_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "desk.log").write_bytes(LOG_TEXT.encode("utf-8"))

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    dmt_path, dmt_log = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute(
            'CREATE TABLE main.desk ('
            'desk_key BIGINT, log_line INTEGER, "time" TIMESTAMP, '
            'level VARCHAR, message VARCHAR)'
        )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    lines = captured.out.splitlines()
    assert lines, captured.out
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    # the fake dmt ran
    assert dmt_log.is_file()
    assert "test" in dmt_log.read_text(encoding="utf-8").splitlines()

    con = duckdb.connect(str(duckdb_path))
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
    assert expected in [tuple(r) for r in prov], prov