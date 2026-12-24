# hotdocs-criterion: sha256:f91742b5007e52b97ae57144817c63ceb847727f05504dc3c74b26b0795bafb5
import datetime
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip()\n"
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):\n"
        "                    target = target[1:-1]\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_012_log_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "desk.log").write_bytes(
        b"2001-03-30 09:14:02,250 INFO deal D-101 approved\n"
        b"2001-03-30 09:14:03 ERROR pricing failed\n"
        b"  at quote()\n"
    )
    duckdb_path = tmp_path / "out.duckdb"
    (w / "factpull.toml").write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)).replace("'", "\"") + "\n",
        encoding="utf-8",
    )

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute(
            'CREATE TABLE main.desk ("desk_key" BIGINT, "log_line" INTEGER, '
            '"time" TIMESTAMP, "level" VARCHAR, "message" VARCHAR)'
        )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out

    assert rc == 0
    assert out.splitlines()[0] == (
        "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    )

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute(
            'SELECT "desk_key", "log_line", "time", "level", "message" '
            'FROM main.desk ORDER BY "desk_key"'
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

    assert (
        "desk",
        "2",
        "message",
        "sources/desk.log",
        "line 2, field message",
        "pricing failed\n  at quote()",
        1.0,
    ) in prov

    time_rows = [
        r for r in prov
        if r[0] == "desk" and r[1] == "1" and r[2] == "time"
    ]
    assert len(time_rows) >= 1
    assert any(
        r[4] == "line 1, field time" and r[5] == "2001-03-30 09:14:02,250"
        for r in time_rows
    )