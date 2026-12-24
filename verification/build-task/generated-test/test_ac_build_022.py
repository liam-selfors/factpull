# hotdocs-criterion: sha256:112dd47f5868588c957c6e195cd3da24825a9f474eaf4b8d141e1db11a0621a0
import os
import shutil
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
    script = tmp_path / "fake_dmt.py"
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                    v = v.replace(\"''\", \"'\")\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    _make_executable(script)
    return script


def _write_fake_claude(tmp_path):
    script = tmp_path / "fake_claude.py"
    log = tmp_path / "claude.log"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write('called\\n')\n"
        "sys.exit(1)\n"
    )
    script.write_text(src, encoding="utf-8")
    _make_executable(script)
    return script, log


def _make_template(tmp_path):
    path = tmp_path / "template.duckdb"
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
    return path


def test_ac_build_022_tables_only_build_resolves_parties_without_model(tmp_path, monkeypatch):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"

    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    (sources / "people.csv").write_bytes(
        b"id,name\n1,Ada\n2,Bo\n3,Jon Smith\n4,John Smith\n"
    )
    (sources / "firms.csv").write_bytes(
        b"firm_id,company\n1,ACME Corporation\n2,Acme Corp\n3,Globex Ltd\n"
    )

    _make_template(tmp_path)
    dmt = _write_fake_dmt(tmp_path)
    claude, claude_log = _write_fake_claude(tmp_path)

    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    assert not claude_log.exists()

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        orgs = con.execute(
            "SELECT members FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        orgs_with_two = [r for r in orgs if int(r[0]) == 2]
        assert len(orgs_with_two) == 1

        jon = con.execute(
            "SELECT party_id FROM main.party_member WHERE name = 'Jon Smith'"
        ).fetchall()
        john = con.execute(
            "SELECT party_id FROM main.party_member WHERE name = 'John Smith'"
        ).fetchall()
    finally:
        con.close()

    assert len(jon) >= 1
    assert len(john) >= 1
    jon_ids = {r[0] for r in jon}
    john_ids = {r[0] for r in john}
    assert jon_ids.isdisjoint(john_ids)