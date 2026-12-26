# hotdocs-criterion: sha256:c3fd747d9864b2ab6209aa65e71515ee9ed4331d78ac6b258389c86275c44094
import datetime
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
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import json",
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
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            m = re.match(" + repr(r"^\s*path:\s*(.*?)\s*$") + ", line)",
        "            if m:",
        "                target = m.group(1)",
        "                break",
        "    if target is not None:",
        "        if len(target) >= 2 and target[0] == \"'\" and target[-1] == \"'\":",
        "            target = target[1:-1].replace(\"''\", \"'\")",
        "        elif len(target) >= 2 and target[0] == '\"' and target[-1] == '\"':",
        "            target = json.loads(target)",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script)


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
        "duckdb_path = " + '"' + duckdb_path.replace("\\", "\\\\").replace('"', '\\"') + '"' + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = str(tmp_path / "template.duckdb")
    con = duckdb.connect(template)
    try:
        con.execute(
            "CREATE TABLE main.desk (desk_key BIGINT, log_line INTEGER, "
            "time TIMESTAMP, level VARCHAR, message VARCHAR)"
        )
    finally:
        con.close()

    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out

    assert rc == 0
    assert out.splitlines()[0] == (
        "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    )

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
        if r[0] == "desk" and r[1] == "2" and r[2] == "message"
    ]
    assert len(message_rows) >= 1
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