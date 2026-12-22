# hotdocs-criterion: sha256:0cbbb03df6a8c95a36446302bc0746e955003de27216bee08bf67c4189dca749
import datetime
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip()\n"
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):\n"
        "                    target = target[1:-1]\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def test_ac_build_012_log_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "desk.log").write_bytes(
        (
            "2001-03-30 09:14:02,250 INFO deal D-101 approved\n"
            "2001-03-30 09:14:03 ERROR pricing failed\n"
            "  at quote()\n"
        ).encode("utf-8")
    )

    duckdb_path = str(tmp_path / "factpull.duckdb")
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

    dmt_cmd, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_cmd)

    code = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert code == 0, captured.err
    lines = captured.out.splitlines()
    assert lines, captured.err
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    with open(log_path, encoding="utf-8") as f:
        assert "apply" in f.read().split()

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT desk_key, log_line, time, level, message FROM main.desk ORDER BY desk_key"
        ).fetchall()
        prov_message = con.execute(
            "SELECT source_id, location, quote, confidence FROM main.factpull_provenance "
            "WHERE entity = 'desk' AND entity_key = '2' AND field = 'message'"
        ).fetchall()
        prov_time = con.execute(
            "SELECT location, quote FROM main.factpull_provenance "
            "WHERE entity = 'desk' AND entity_key = '1' AND field = 'time'"
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2
    assert rows[0][2] == datetime.datetime(2001, 3, 30, 9, 14, 2, 250000)
    assert rows[1][1] == 2
    assert rows[1][3] == "ERROR"
    assert rows[1][4] == "pricing failed\n  at quote()"

    assert (
        "sources/desk.log",
        "line 2, field message",
        "pricing failed\n  at quote()",
        1.0,
    ) in [(r[0], r[1], r[2], float(r[3])) for r in prov_message]

    assert ("line 1, field time", "2001-03-30 09:14:02,250") in [
        (r[0], r[1]) for r in prov_time
    ]