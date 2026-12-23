# hotdocs-criterion: sha256:38a8ef9cc92c1f0b36c60709a4223f1e4a9f1d8eb30729c48d90278ae23eb55a
import datetime
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import re\n"
        + "import shutil\n"
        + "import sys\n"
        + "LOG = " + repr(log_path) + "\n"
        + "TEMPLATE = " + repr(template) + "\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        + "    with open('profiles.yml') as f:\n"
        + "        text = f.read()\n"
        + r"    m = re.search(r'^\s*path:\s*(.+?)\s*$', text, re.M)" + "\n"
        + "    p = m.group(1)\n"
        + "    if len(p) >= 2 and p[0] == p[-1] and p[0] in ('\"', \"'\"):\n"
        + "        p = p[1:-1]\n"
        + "    shutil.copyfile(TEMPLATE, p)\n"
        + "if arg == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    script.write_text(src)
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def _make_template(tmp_path):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        con.execute(
            "CREATE TABLE main.desk (desk_key BIGINT, log_line INTEGER, "
            "time TIMESTAMP, level VARCHAR, message VARCHAR)"
        )
    finally:
        con.close()


def test_ac_build_012_log_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + '"' + duckdb_path.replace("\\", "\\\\") + '"' + "\n"
    )
    (w / "factpull.toml").write_text(toml)
    (w / "sources" / "desk.log").write_bytes(
        b"2001-03-30 09:14:02,250 INFO deal D-101 approved\n"
        b"2001-03-30 09:14:03 ERROR pricing failed\n"
        b"  at quote()\n"
    )

    _make_template(tmp_path)
    dmt, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    code = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out

    assert code == 0, out
    assert out.splitlines()[0] == (
        "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    )

    assert os.path.exists(duckdb_path)
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT desk_key, log_line, time, level, message FROM main.desk "
            "ORDER BY desk_key"
        ).fetchall()
        prov_message = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance "
            "WHERE entity = 'desk' AND entity_key = '2' AND field = 'message'"
        ).fetchall()
        prov_time = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance "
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
        "desk",
        "2",
        "message",
        "sources/desk.log",
        "line 2, field message",
        "pricing failed\n  at quote()",
        1.0,
    ) in prov_message

    assert any(
        r[0] == "desk"
        and r[1] == "1"
        and r[2] == "time"
        and r[4] == "line 1, field time"
        and r[5] == "2001-03-30 09:14:02,250"
        for r in prov_time
    ), prov_time