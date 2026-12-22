# hotdocs-criterion: sha256:43ef7dbf32f3bd58f8e287f2a3c14329ca0b4dde47291a9040b3870bc25d14f0
import os
import shutil
import stat
import sys

import duckdb

import build_task


LOG_TEXT = (
    "2001-03-30 09:14:02 INFO deal D-101 approved\n"
    "2001-03-30 09:14:03 ERROR pricing failed\n"
    "  at quote()\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt_calls.log"
    template_path = tmp_path / "template.duckdb"
    script_path = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            stripped = line.strip()\n"
        "            if stripped.startswith('path:'):\n"
        "                value = stripped[len('path:'):].strip()\n"
        "                if len(value) >= 2 and value[0] == value[-1] and value[0] in ('\"', \"'\"):\n"
        "                    value = value[1:-1]\n"
        "                target = value\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path, template_path


def test_ac_build_012_log_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "desk.log").write_bytes(LOG_TEXT.encode("utf-8"))

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    script_path, log_path, template_path = _write_fake_dmt(tmp_path)

    con = duckdb.connect(str(template_path))
    try:
        con.execute(
            "CREATE TABLE main.desk (desk_key BIGINT, log_line INTEGER, "
            "time TIMESTAMP, level VARCHAR, message VARCHAR)"
        )
    finally:
        con.close()
    wal = str(template_path) + ".wal"
    if os.path.exists(wal):
        os.remove(wal)

    monkeypatch.setenv("FACTPULL_DMT", str(script_path))

    rc = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    lines = captured.out.splitlines()
    assert lines, captured.err
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    assert log_path.exists()
    calls = log_path.read_text(encoding="utf-8").splitlines()
    assert "apply" in calls

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT log_line, level, message FROM main.desk ORDER BY desk_key"
        ).fetchall()
        assert len(rows) == 2
        second = rows[1]
        assert second[0] == 2
        assert second[1] == "ERROR"
        assert second[2] == "pricing failed\n  at quote()"

        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance "
            "WHERE entity = 'desk' AND entity_key = '2' AND field = 'message'"
        ).fetchall()
    finally:
        con.close()

    expected = (
        "desk",
        "2",
        "message",
        "sources/desk.log",
        "line 2, field message",
        "pricing failed\n  at quote()",
        1.0,
    )
    matching = [tuple(r) for r in prov if tuple(r) == expected]
    assert matching, prov