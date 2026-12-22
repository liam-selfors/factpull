# hotdocs-criterion: sha256:89c24b409f815ed69ec78a1920f41c180a980cd7bb419bd228d5173d5a859856
import datetime
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FAKE_DMT_BODY = (
    "import os\n"
    "import shutil\n"
    "import sys\n"
    "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    "with open(LOG, 'a', encoding='utf-8') as fh:\n"
    "    fh.write(arg + '\\n')\n"
    "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
    "    target = None\n"
    "    if os.path.exists('profiles.yml'):\n"
    "        with open('profiles.yml', encoding='utf-8') as fh:\n"
    "            for line in fh:\n"
    "                s = line.strip()\n"
    "                if s.startswith('path:'):\n"
    "                    target = s[len('path:'):].strip()\n"
    "                    if len(target) >= 2 and target[0] == target[-1] and target[0] in QUOTES:\n"
    "                        target = target[1:-1]\n"
    "    if target:\n"
    "        shutil.copyfile(TEMPLATE, target)\n"
    "if arg == 'test':\n"
    "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    "sys.exit(0)\n"
)


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        + "LOG = " + repr(str(log_path)) + "\n"
        + "TEMPLATE = " + repr(str(template)) + "\n"
        + "QUOTES = " + repr("'\"") + "\n"
        + FAKE_DMT_BODY
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def test_ac_build_012_log_rows_and_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "desk.log").write_bytes(
        (
            "2001-03-30 09:14:02,250 INFO deal D-101 approved\n"
            "2001-03-30 09:14:03 ERROR pricing failed\n"
            "  at quote()\n"
        ).encode("utf-8")
    )
    duckdb_path = tmp_path / "factpull.duckdb"
    (workspace / "factpull.toml").write_text(
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute(
            "CREATE TABLE main.desk (desk_key BIGINT, log_line INTEGER, "
            "time TIMESTAMP, level VARCHAR, message VARCHAR)"
        )
    finally:
        con.close()

    script, _log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    code = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert code == 0, captured.err
    lines = captured.out.splitlines()
    assert lines, captured.err
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT log_line, time, level, message FROM main.desk ORDER BY desk_key"
        ).fetchall()
        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2
    assert rows[0][1] == datetime.datetime(2001, 3, 30, 9, 14, 2, 250000)
    assert rows[1][0] == 2
    assert rows[1][2] == "ERROR"
    assert rows[1][3] == "pricing failed\n  at quote()"

    message_rows = [
        r for r in prov
        if r[0] == "desk" and r[1] == "2" and r[2] == "message"
    ]
    assert any(
        r[3] == "sources/desk.log"
        and r[4] == "line 2, field message"
        and r[5] == "pricing failed\n  at quote()"
        and r[6] == 1.0
        for r in message_rows
    ), message_rows

    time_rows = [r for r in prov if r[1] == "1" and r[2] == "time"]
    assert any(
        r[4] == "line 1, field time" and r[5] == "2001-03-30 09:14:02,250"
        for r in time_rows
    ), time_rows