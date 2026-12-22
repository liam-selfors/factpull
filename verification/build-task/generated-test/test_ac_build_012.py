# hotdocs-criterion: sha256:6e4e82a49a1ce62d9795d886305b294b2af0ef42f74ef0bdd9d4258b609850a6
import datetime
import os
import stat
import sys

import duckdb

import build_task


LOG_TEXT = (
    "2001-03-30 09:14:02,250 INFO deal D-101 approved\n"
    "2001-03-30 09:14:03 ERROR pricing failed\n"
    "  at quote()\n"
)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt_calls.log")
    template = str(tmp_path / "template.duckdb")
    script_path = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == \"'\" and v[-1] == \"'\":\n"
        "                    v = v[1:-1].replace(\"''\", \"'\")\n"
        "                elif len(v) >= 2 and v[0] == '\"' and v[-1] == '\"':\n"
        "                    v = v[1:-1]\n"
        "                path = v\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    os.chmod(
        script_path,
        os.stat(script_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH,
    )
    return str(script_path), log_path


def _make_template(tmp_path):
    template = str(tmp_path / "template.duckdb")
    con = duckdb.connect(template)
    try:
        con.execute(
            "CREATE TABLE main.desk (desk_key BIGINT, log_line INTEGER, "
            "time TIMESTAMP, level VARCHAR, message VARCHAR)"
        )
    finally:
        con.close()
    return template


def test_ac_build_012_log_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "desk.log").write_bytes(LOG_TEXT.encode("utf-8"))

    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    _make_template(tmp_path)
    dmt_path, _log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)

    code = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert code == 0, captured.err
    lines = captured.out.splitlines()
    assert lines, captured.err
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT desk_key, log_line, time, level, message FROM main.desk ORDER BY desk_key"
        ).fetchall()
        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2
    first, second = rows
    assert first[2] == datetime.datetime(2001, 3, 30, 9, 14, 2, 250000)
    assert second[1] == 2
    assert second[3] == "ERROR"
    assert second[4] == "pricing failed\n  at quote()"

    expected_message = (
        "desk",
        "2",
        "message",
        "sources/desk.log",
        "line 2, field message",
        "pricing failed\n  at quote()",
        1.0,
    )
    assert expected_message in prov, prov

    time_rows = [
        r for r in prov
        if r[1] == "1" and r[2] == "time"
        and r[4] == "line 1, field time"
        and r[5] == "2001-03-30 09:14:02,250"
    ]
    assert time_rows, prov