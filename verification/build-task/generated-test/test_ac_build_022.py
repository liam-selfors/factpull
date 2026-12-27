# hotdocs-criterion: sha256:e937176e5fb9f42c5c16b5eb04e9cd104b1ee936f2518381d9da34fce7ff8c5d
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_executable(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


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
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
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
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)).replace("'", '"') + "\n"
    )
    # Use a TOML literal string to avoid escaping issues in the path.
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[output]\n"
        "duckdb_path = '" + str(duckdb_path) + "'\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources" / "people.csv").write_text(
        "id,name\n1,Ada\n2,Bo\n3,Jon Smith\n4,John Smith\n", encoding="utf-8"
    )
    (w / "sources" / "firms.csv").write_text(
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
    monkeypatch.chdir(tmp_path)

    code = build_task.main(["build", "--workspace", str(w)], repo_root=str(tmp_path))

    assert code == 0
    assert not claude_log.exists()

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        org_rows = con.execute(
            "SELECT party_id, members FROM main.party WHERE kind = 'organization' AND members = 2"
        ).fetchall()
        assert len(org_rows) == 1
        assert int(org_rows[0][1]) == 2

        jon = con.execute(
            "SELECT party_id FROM main.party_member WHERE name = 'Jon Smith'"
        ).fetchall()
        john = con.execute(
            "SELECT party_id FROM main.party_member WHERE name = 'John Smith'"
        ).fetchall()
    finally:
        con.close()

    assert len(jon) == 1
    assert len(john) == 1
    assert jon[0][0] != john[0][0]