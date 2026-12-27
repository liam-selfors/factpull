# hotdocs-criterion: sha256:451fc1bb16a13335a419bbf7c01046965ea41c841557fb849563df16f5b54c49
import datetime
import json
import os
import stat
import sys

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    lines = [
        "#!" + sys.executable,
        "import os",
        "import re",
        "import shutil",
        "import sys",
        "LOG = " + repr(log_path),
        "TEMPLATE = " + repr(template),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    text = open('profiles.yml', encoding='utf-8').read()",
        "    m = re.search(" + repr(r"^\s*path:\s*(.+?)\s*$") + ", text, re.M)",
        "    p = m.group(1)",
        "    if len(p) >= 2 and p[0] == p[-1] and p[0] in " + repr("'\"") + ":",
        "        p = p[1:-1]",
        "    shutil.copyfile(TEMPLATE, p)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script = tmp_path / "fake_dmt"
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def test_ac_build_012_log_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    import duckdb

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    (w / "factpull.toml").write_text(
        "[sources]\n"
        'paths = ["sources"]\n'
        "\n"
        "[model]\n"
        'provider = "none"\n'
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n",
        encoding="utf-8",
    )
    (w / "sources" / "desk.log").write_bytes(
        (
            "2001-03-30 09:14:02,250 INFO deal D-101 approved\n"
            "2001-03-30 09:14:03 ERROR pricing failed\n"
            "  at quote()\n"
        ).encode("utf-8")
    )

    template = str(tmp_path / "template.duckdb")
    con = duckdb.connect(template)
    try:
        con.execute(
            "CREATE TABLE main.desk (desk_key BIGINT, log_line INTEGER, "
            "time TIMESTAMP, level VARCHAR, message VARCHAR)"
        )
    finally:
        con.close()

    dmt, dmt_log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out

    assert rc == 0, out
    assert out.splitlines()[0] == (
        "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    )

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute(
            'SELECT desk_key, log_line, "time", level, message '
            "FROM main.desk ORDER BY desk_key"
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

    msg = [
        r for r in prov
        if r[0] == "desk" and r[1] == "2" and r[2] == "message"
    ]
    assert msg, prov
    assert any(
        r[3] == "sources/desk.log"
        and r[4] == "line 2, field message"
        and r[5] == "pricing failed\n  at quote()"
        and r[6] == 1.0
        for r in msg
    ), msg

    tm = [
        r for r in prov
        if r[1] == "1" and r[2] == "time"
    ]
    assert tm, prov
    assert any(
        r[4] == "line 1, field time" and r[5] == "2001-03-30 09:14:02,250"
        for r in tm
    ), tm