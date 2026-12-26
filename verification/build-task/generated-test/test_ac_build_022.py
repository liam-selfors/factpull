# hotdocs-criterion: sha256:a435764f05f35475b1544b4b4c8e2cc55b15ae5c292fc5f09fa01a386723cf90
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_executable(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def make_fake_dmt(tmp_path, log_path, template_path):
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
        "                target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0errored'.replace('0errored', '0 errored'))\n"
        "sys.exit(0)\n"
    )
    write_executable(script, src)
    return script


def make_fake_claude(tmp_path, log_path):
    script = tmp_path / "fake_claude.py"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write('called\\n')\n"
        "sys.exit(1)\n"
    )
    write_executable(script, src)
    return script


def make_template(template_path):
    con = duckdb.connect(str(template_path))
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
    duckdb_path = tmp_path / "out.duckdb"
    (w / "factpull.toml").write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)).replace("'", "\"") + "\n",
        encoding="utf-8",
    )
    (sources / "people.csv").write_text(
        "id,name\n1,Ada\n2,Bo\n3,Jon Smith\n4,John Smith\n", encoding="utf-8"
    )
    (sources / "firms.csv").write_text(
        "firm_id,company\n1,ACME Corporation\n2,Acme Corp\n3,Globex Ltd\n", encoding="utf-8"
    )

    template_path = tmp_path / "template.duckdb"
    make_template(template_path)

    dmt_log = tmp_path / "dmt.log"
    claude_log = tmp_path / "claude.log"
    dmt = make_fake_dmt(tmp_path, dmt_log, template_path)
    claude = make_fake_claude(tmp_path, claude_log)

    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.chdir(tmp_path)

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    assert not claude_log.exists()

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        org_rows = con.execute(
            "SELECT members FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        assert sum(1 for (m,) in org_rows if int(m) == 2) == 1
        assert [int(m) for (m,) in org_rows].count(2) == 1

        smiths = con.execute(
            "SELECT name, party_id FROM main.party_member "
            "WHERE name IN ('Jon Smith', 'John Smith')"
        ).fetchall()
    finally:
        con.close()

    by_name = {}
    for name, party_id in smiths:
        by_name.setdefault(name, set()).add(party_id)
    assert "Jon Smith" in by_name
    assert "John Smith" in by_name
    assert by_name["Jon Smith"].isdisjoint(by_name["John Smith"])