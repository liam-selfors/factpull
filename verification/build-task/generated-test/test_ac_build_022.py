# hotdocs-criterion: sha256:b2137fa5e08bcadb1dd17fefe0ea94301717b88f0a5b577db503e6df846b4197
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
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _fake_dmt_source(log_path, template_path):
    lines = [
        "#!" + sys.executable,
        "import json",
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + " + repr("\n") + ")",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[len('path:'):].strip()",
        "                if len(v) >= 2 and v[0] == \"'\" and v[-1] == \"'\":",
        "                    v = v[1:-1].replace(\"''\", \"'\")",
        "                elif len(v) >= 2 and v[0] == '\"' and v[-1] == '\"':",
        "                    v = json.loads(v)",
        "                target = v",
        "                break",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    return "\n".join(lines) + "\n"


def _fake_claude_source(log_path):
    lines = [
        "#!" + sys.executable,
        "import sys",
        "LOG = " + repr(str(log_path)),
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write('called' + " + repr("\n") + ")",
        "sys.exit(1)",
    ]
    return "\n".join(lines) + "\n"


def _make_template(template_path):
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
    duckdb_path = w / "factpull.duckdb"

    # factpull.toml defaults (provider "anthropic"), duckdb_path inside tmp_path
    toml_text = "[output]\n" + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    (sources / "people.csv").write_text(
        "id,name\n1,Ada\n2,Bo\n3,Jon Smith\n4,John Smith\n", encoding="utf-8"
    )
    (sources / "firms.csv").write_text(
        "firm_id,company\n1,ACME Corporation\n2,Acme Corp\n3,Globex Ltd\n", encoding="utf-8"
    )

    template_path = tmp_path / "template.duckdb"
    _make_template(template_path)

    dmt_log = tmp_path / "dmt.log"
    dmt_script = tmp_path / "fake_dmt"
    _write_executable(dmt_script, _fake_dmt_source(dmt_log, template_path))

    claude_log = tmp_path / "claude.log"
    claude_script = tmp_path / "fake_claude"
    _write_executable(claude_script, _fake_claude_source(claude_log))

    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude_script))

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    assert not claude_log.exists()

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        org_rows = con.execute(
            "SELECT party_id, members FROM main.party WHERE kind = 'organization' AND members = 2"
        ).fetchall()
        assert len(org_rows) == 1
        assert int(org_rows[0][1]) == 2

        member_rows = con.execute(
            "SELECT name, party_id FROM main.party_member WHERE name IN ('Jon Smith', 'John Smith')"
        ).fetchall()
    finally:
        con.close()

    by_name = {}
    for name, party_id in member_rows:
        by_name.setdefault(name, set()).add(party_id)
    assert "Jon Smith" in by_name
    assert "John Smith" in by_name
    assert by_name["Jon Smith"].isdisjoint(by_name["John Smith"])