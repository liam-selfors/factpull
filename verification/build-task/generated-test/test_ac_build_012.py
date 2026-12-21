# hotdocs-criterion: sha256:693ff549eb1c693c635eaa644e379ab7e59d41b4e80e258e59fca3d7859d22e4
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
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_012_log_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "factpull.duckdb"
    (w / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )
    (w / "sources" / "desk.log").write_bytes(
        (
            "2001-03-30 09:14:02 INFO deal D-101 approved\n"
            "2001-03-30 09:14:03 ERROR pricing failed\n"
            "  at quote()\n"
        ).encode("utf-8")
    )

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute(
            "CREATE TABLE main.desk (desk_key BIGINT, log_line INTEGER, "
            "time TIMESTAMP, level VARCHAR, message VARCHAR)"
        )
        con.execute("CHECKPOINT")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    code = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert code == 0, captured.err
    lines = captured.out.splitlines()
    assert lines, captured.out
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    assert log_path.exists()
    assert "apply" in log_path.read_text(encoding="utf-8").split()

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT desk_key, log_line, level, message FROM main.desk ORDER BY desk_key"
        ).fetchall()
        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2
    second = rows[1]
    assert second[1] == 2
    assert second[2] == "ERROR"
    assert second[3] == "pricing failed\n  at quote()"

    expected = (
        "desk",
        "2",
        "message",
        "sources/desk.log",
        "line 2, field message",
        "pricing failed\n  at quote()",
    )
    matches = [r for r in prov if tuple(r[:6]) == expected]
    assert matches, prov
    assert any(float(r[6]) == 1.0 for r in matches)