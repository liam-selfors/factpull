# hotdocs-criterion: sha256:c381a514756983db70e356f1059c89b17e7ce736248974c73fc9d053daa09e72
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_executable(path):
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import json\n"
        "import os\n"
        "import re\n"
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
        "            m = re.match(r'^\\s*path:\\s*(.*?)\\s*$', line)\n"
        "            if m:\n"
        "                target = m.group(1)\n"
        "                break\n"
        "    if target is not None:\n"
        "        if target.startswith(\"'\") and target.endswith(\"'\"):\n"
        "            target = target[1:-1].replace(\"''\", \"'\")\n"
        "        elif target.startswith('\"') and target.endswith('\"'):\n"
        "            target = json.loads(target)\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    _make_executable(str(script))
    return str(script)


def _write_fake_claude(tmp_path):
    log_path = str(tmp_path / "claude.log")
    script = tmp_path / "fake_claude.py"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(log_path) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write('called\\n')\n"
        "sys.exit(1)\n"
    )
    script.write_text(src, encoding="utf-8")
    _make_executable(str(script))
    return str(script), log_path


def _write_template(tmp_path):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        con.execute("CREATE TABLE main.people (id INTEGER, name VARCHAR)")
        con.execute("CREATE TABLE main.firms (firm_id INTEGER, company VARCHAR)")
        con.execute(
            "CREATE TABLE main.party (party_id VARCHAR, kind VARCHAR, name VARCHAR, "
            "email VARCHAR, members BIGINT)"
        )
        con.execute(
            "CREATE TABLE main.party_member (member_kind VARCHAR, member_ref VARCHAR, "
            "party_id VARCHAR, source_id VARCHAR, name VARCHAR, email VARCHAR)"
        )
    finally:
        con.close()


def test_ac_build_022_tables_only_build_resolves_parties_without_model(tmp_path, monkeypatch):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + '"' + duckdb_path.replace("\\", "\\\\") + '"' + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (sources / "people.csv").write_text(
        "id,name\n1,Ada\n2,Bo\n3,Jon Smith\n4,John Smith\n", encoding="utf-8"
    )
    (sources / "firms.csv").write_text(
        "firm_id,company\n1,ACME Corporation\n2,Acme Corp\n3,Globex Ltd\n", encoding="utf-8"
    )

    _write_template(tmp_path)
    dmt = _write_fake_dmt(tmp_path)
    claude, claude_log = _write_fake_claude(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_CLAUDE", claude)

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    assert not os.path.exists(claude_log)

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        org_rows = con.execute(
            "SELECT members FROM main.party WHERE kind = 'organization' AND members = 2"
        ).fetchall()
        smith = con.execute(
            "SELECT name, party_id FROM main.party_member "
            "WHERE name IN ('Jon Smith', 'John Smith')"
        ).fetchall()
    finally:
        con.close()

    assert len(org_rows) == 1
    names = {row[0] for row in smith}
    assert names == {"Jon Smith", "John Smith"}
    by_name = {row[0]: row[1] for row in smith}
    assert by_name["Jon Smith"] != by_name["John Smith"]