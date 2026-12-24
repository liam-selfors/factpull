# hotdocs-criterion: sha256:505f9e1692111504f8a6f7c31591ceb9b6c9604375b6f43bd0e5d53a6b2ba850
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


def _write_fake_dmt(tmp_path, log_path, template_path):
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "log_path = " + repr(str(log_path)),
        "template = " + repr(str(template_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(log_path, 'a', encoding='utf-8') as fh:",
        "    fh.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(template):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as fh:",
        "        for line in fh:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[5:].strip()",
        "                if len(v) >= 2 and v[0] == \"'\" and v[-1] == \"'\":",
        "                    v = v[1:-1].replace(\"''\", \"'\")",
        "                elif len(v) >= 2 and v[0] == '\"' and v[-1] == '\"':",
        "                    v = v[1:-1]",
        "                target = v",
        "    if target:",
        "        shutil.copyfile(template, target)",
        "if cmd == 'plan':",
        "    os.makedirs('target', exist_ok=True)",
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as fh:",
        "        fh.write(" + repr('{"steps": []}') + ")",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script = tmp_path / "fake_dmt"
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_012_log_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "desk.log").write_bytes(LOG_TEXT.encode("utf-8"))

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)).replace("'", "\"") + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute(
            "CREATE TABLE main.desk (desk_key BIGINT, log_line INTEGER, "
            "time TIMESTAMP, level VARCHAR, message VARCHAR)"
        )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    out_lines = captured.out.splitlines()
    assert out_lines, captured.err
    assert out_lines[0] == (
        "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    )

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT log_line, time, level, message FROM main.desk ORDER BY log_line"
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
    assert len(message_rows) >= 1, prov
    m = message_rows[0]
    assert m[3] == "sources/desk.log"
    assert m[4] == "line 2, field message"
    assert m[5] == "pricing failed\n  at quote()"
    assert m[6] == 1.0

    time_rows = [
        r for r in prov
        if r[0] == "desk" and r[1] == "1" and r[2] == "time"
    ]
    assert len(time_rows) >= 1, prov
    t = time_rows[0]
    assert t[4] == "line 1, field time"
    assert t[5] == "2001-03-30 09:14:02,250"