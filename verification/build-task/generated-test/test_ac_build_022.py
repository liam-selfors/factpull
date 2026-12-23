# hotdocs-criterion: sha256:14a7978982bc1f67854c3aaa8bc323771c5bcf645da93e2ae826c530f4f60744
import json
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _write_executable(path, text):
    path.write_text(text, encoding="utf-8")
    mode = os.stat(str(path)).st_mode
    os.chmod(str(path), mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _fake_dmt_source(log_path, template_path):
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip()",
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):",
        "                    target = target[1:-1]",
        "                break",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    return "\n".join(lines)


def _fake_claude_source(log_path):
    lines = [
        "#!" + sys.executable,
        "import sys",
        "LOG = " + repr(str(log_path)),
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write('called\\n')",
        "sys.exit(1)",
        "",
    ]
    return "\n".join(lines)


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
        con.execute("CHECKPOINT")
    finally:
        con.close()


def test_ac_build_022_tables_only_build_resolves_parties_without_model(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    (w / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + json.dumps(str(duckdb_path)) + "\n",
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
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    code = build_task.main(["build", "--workspace", str(w)], repo_root=_repo_root())
    captured = capsys.readouterr()

    assert code == 0, captured.out + captured.err
    assert not claude_log.exists()

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        org_rows = con.execute(
            "SELECT party_id, members FROM main.party WHERE kind = 'organization' AND members = 2"
        ).fetchall()
        smith_parties = con.execute(
            "SELECT name, party_id FROM main.party_member WHERE name IN ('Jon Smith', 'John Smith')"
        ).fetchall()
    finally:
        con.close()

    assert len(org_rows) == 1
    names = {row[0] for row in smith_parties}
    assert names == {"Jon Smith", "John Smith"}
    jon = {row[1] for row in smith_parties if row[0] == "Jon Smith"}
    john = {row[1] for row in smith_parties if row[0] == "John Smith"}
    assert len(jon) == 1 and len(john) == 1
    assert jon.isdisjoint(john)