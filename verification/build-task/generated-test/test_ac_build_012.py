# hotdocs-criterion: sha256:d17425af2885babaa62c8f900e3353854890306064d987c073840eff4de5a266
"""AC-BUILD-012: a log source's table is read and batched through table-ingest.

Covers R-BUILD-002.
"""
import datetime
import json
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt_calls.log")
    template = str(tmp_path / "template.duckdb")
    script_path = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(log_path),
        "TEMPLATE = " + repr(template),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip()",
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):",
        "                    target = target[1:-1]",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def _make_template(tmp_path):
    template = str(tmp_path / "template.duckdb")
    con = duckdb.connect(template)
    try:
        con.execute(
            "CREATE TABLE main.desk (desk_key BIGINT, log_line INTEGER, "
            "time TIMESTAMP, level VARCHAR, message VARCHAR)"
        )
        con.execute("CHECKPOINT")
    finally:
        con.close()


def test_ac_build_012_log_table_batches_through_table_ingest(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "desk.log").write_bytes(LOG_TEXT.encode("utf-8"))

    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    dmt_path, dmt_log = _write_fake_dmt(tmp_path)
    _make_template(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)

    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out

    assert rc == 0, out
    assert out.splitlines()[0] == (
        "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    )

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT desk_key, log_line, time, level, message FROM main.desk "
            "ORDER BY desk_key"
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
    assert any(
        r[3] == "sources/desk.log"
        and r[4] == "line 2, field message"
        and r[5] == "pricing failed\n  at quote()"
        and r[6] == 1.0
        for r in message_rows
    ), prov

    assert any(
        r[0] == "desk"
        and r[1] == "1"
        and r[2] == "time"
        and r[4] == "line 1, field time"
        and r[5] == "2001-03-30 09:14:02,250"
        for r in prov
    ), prov