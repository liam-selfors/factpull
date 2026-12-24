# hotdocs-criterion: sha256:4abe66fe7d4582c97342ff84bd689ae7eec14db214245cf3db28d44a1d29daa0
import os
import stat
import sys

import duckdb

import build_task


def _write_executable(path, text):
    path.write_text(text, encoding="utf-8")
    mode = os.stat(str(path)).st_mode
    os.chmod(str(path), mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _fake_dmt_source(log_path, template_path):
    return (
        "#!" + sys.executable + "\n"
        "import os, shutil, sys\n"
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
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\\'', '\"'):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )


def _fake_claude_source(log_path):
    return (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write('called\\n')\n"
        "sys.exit(1)\n"
    )


def _make_template(path):
    con = duckdb.connect(str(path))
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
        "duckdb_path = " + repr(str(duckdb_path)).replace("'", '"') + "\n",
        encoding="utf-8",
    )
    (sources / "people.csv").write_text(
        "id,name\n1,Ada\n2,Bo\n3,Jon Smith\n4,John Smith\n", encoding="utf-8"
    )
    (sources / "firms.csv").write_text(
        "firm_id,company\n1,ACME Corporation\n2,Acme Corp\n3,Globex Ltd\n", encoding="utf-8"
    )

    template = tmp_path / "template.duckdb"
    _make_template(template)

    dmt_log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt"
    _write_executable(dmt, _fake_dmt_source(dmt_log, template))

    claude_log = tmp_path / "claude.log"
    claude = tmp_path / "fake_claude"
    _write_executable(claude, _fake_claude_source(claude_log))

    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    assert not claude_log.exists()

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        orgs = con.execute(
            "SELECT name, members FROM main.party WHERE kind = 'organization' AND members = 2"
        ).fetchall()
        assert len(orgs) == 1, orgs

        rows = con.execute(
            "SELECT name, party_id FROM main.party_member "
            "WHERE name IN ('Jon Smith', 'John Smith')"
        ).fetchall()
    finally:
        con.close()

    by_name = {}
    for name, party_id in rows:
        by_name.setdefault(name, set()).add(party_id)
    assert "Jon Smith" in by_name and "John Smith" in by_name, rows
    assert by_name["Jon Smith"].isdisjoint(by_name["John Smith"])