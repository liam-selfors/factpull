# hotdocs-criterion: sha256:31c98f7abac1c67dd2f4c399a9841cafca76ef843ab72bf144d2a66e09719e1e
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_executable(path):
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml') as f:\n"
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
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w') as f:\n"
        "        f.write('{\"steps\": []}')\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src)
    _make_executable(script)
    return script


def _write_fake_claude(tmp_path):
    log_path = tmp_path / "claude.log"
    script = tmp_path / "fake_claude.py"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write('called\\n')\n"
        "sys.exit(1)\n"
    )
    script.write_text(src)
    _make_executable(script)
    return script, log_path


def _make_template(tmp_path):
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
    w = tmp_path / "ws"
    w.mkdir()
    duckdb_path = tmp_path / "out.duckdb"
    (w / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    sources = w / "sources"
    sources.mkdir()
    (sources / "people.csv").write_text("id,name\n1,Ada\n2,Bo\n3,Jon Smith\n4,John Smith\n")
    (sources / "firms.csv").write_text(
        "firm_id,company\n1,ACME Corporation\n2,Acme Corp\n3,Globex Ltd\n"
    )

    dmt = _write_fake_dmt(tmp_path)
    claude, claude_log = _write_fake_claude(tmp_path)
    _make_template(tmp_path)

    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.chdir(tmp_path)

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    assert not claude_log.exists()

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        org_rows = con.execute(
            "SELECT members FROM main.party WHERE kind = 'organization' AND members = 2"
        ).fetchall()
        assert len(org_rows) == 1
        assert int(org_rows[0][0]) == 2

        rows = con.execute(
            "SELECT name, party_id FROM main.party_member "
            "WHERE name IN ('Jon Smith', 'John Smith')"
        ).fetchall()
    finally:
        con.close()

    by_name = {}
    for name, party_id in rows:
        by_name.setdefault(name, set()).add(party_id)
    assert "Jon Smith" in by_name
    assert "John Smith" in by_name
    assert by_name["Jon Smith"].isdisjoint(by_name["John Smith"])