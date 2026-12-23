# hotdocs-criterion: sha256:0113d9943b0b5906a29d608bace563c8249e59e3358111046eb72b539f7ce3f7
import datetime
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    os.chmod(
        str(script_path),
        os.stat(str(script_path)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH,
    )
    return str(script_path), log_path


def test_ac_build_012_log_rows_and_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    with open(str(sources / "desk.log"), "w", encoding="utf-8", newline="") as f:
        f.write(LOG_TEXT)

    duckdb_path = str(tmp_path / "out.duckdb")
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    template = str(tmp_path / "template.duckdb")
    con = duckdb.connect(template)
    try:
        con.execute(
            "CREATE TABLE main.desk (desk_key BIGINT, log_line INTEGER, "
            "time TIMESTAMP, level VARCHAR, message VARCHAR)"
        )
    finally:
        con.close()

    dmt_path, dmt_log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)

    rc = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert rc == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    lines = captured.out.splitlines()
    assert lines, "no stdout"
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    with open(dmt_log, encoding="utf-8") as f:
        calls = [line.strip() for line in f if line.strip()]
    assert "apply" in calls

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
    assert rows[0][2] == datetime.datetime(2001, 3, 30, 9, 14, 2, 250000)
    assert rows[1][1] == 2
    assert rows[1][3] == "ERROR"
    assert rows[1][4] == "pricing failed\n  at quote()"

    message_rows = [
        r for r in prov
        if r[0] == "desk"
        and r[1] == "2"
        and r[2] == "message"
        and r[3] == "sources/desk.log"
        and r[4] == "line 2, field message"
        and r[5] == "pricing failed\n  at quote()"
        and r[6] == 1.0
    ]
    assert message_rows, "no matching message provenance row in " + repr(prov)

    time_rows = [
        r for r in prov
        if r[0] == "desk"
        and r[1] == "1"
        and r[2] == "time"
        and r[4] == "line 1, field time"
        and r[5] == "2001-03-30 09:14:02,250"
    ]
    assert time_rows, "no matching time provenance row in " + repr(prov)