# hotdocs-criterion: sha256:aa59d82ca4619694c392e7b89905b93fab7ff061c9ad46f31cd4782eb0b0f00f
import json
import os
import re
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(base, log_path, template_path):
    script = base / "fake_dmt.py"
    src = ""
    src += "#!" + sys.executable + "\n"
    src += "import os\n"
    src += "import shutil\n"
    src += "import sys\n"
    src += "LOG = " + repr(str(log_path)) + "\n"
    src += "TEMPLATE = " + repr(str(template_path)) + "\n"
    src += "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    src += "with open(LOG, 'a', encoding='utf-8') as f:\n"
    src += "    f.write(cmd + '\\n')\n"
    src += "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
    src += "    target = None\n"
    src += "    with open('profiles.yml', encoding='utf-8') as f:\n"
    src += "        for line in f:\n"
    src += "            s = line.strip()\n"
    src += "            if s.startswith('path:'):\n"
    src += "                target = s[len('path:'):].strip().strip('\"').strip(\"'\")\n"
    src += "    if target:\n"
    src += "        shutil.copyfile(TEMPLATE, target)\n"
    src += "if cmd == 'test':\n"
    src += "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    src += "sys.exit(0)\n"
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _write_fake_llm_client(repo_root, call_log):
    d = repo_root / "gen" / "llm-client"
    d.mkdir(parents=True)
    src = ""
    src += "CALL_LOG = " + repr(str(call_log)) + "\n"
    src += "\n"
    src += "class LlmError(Exception):\n"
    src += "    category = 'fake'\n"
    src += "\n"
    src += "def call(system, user, schema, *, model, cache_dir=None, **kwargs):\n"
    src += "    with open(CALL_LOG, 'a', encoding='utf-8') as f:\n"
    src += "        f.write('call\\n')\n"
    src += "    raise LlmError('no model call may be made in this test')\n"
    (d / "llm_client.py").write_text(src, encoding="utf-8")


def _make_workspace(base, csvs):
    w = base / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = base / "out.duckdb"
    toml = ""
    toml += "[model]\n"
    toml += "provider = \"none\"\n"
    toml += "\n"
    toml += "[output]\n"
    toml += "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in csvs.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    return w, duckdb_path


def _make_template(path, statements):
    con = duckdb.connect(str(path))
    try:
        for stmt in statements:
            con.execute(stmt)
    finally:
        con.close()


def _entity_names(w):
    text = (w / "model" / "models" / "factpull.yml").read_text(encoding="utf-8")
    names = []
    for m in re.finditer(r"^- name: (.*)$", text, flags=re.MULTILINE):
        names.append(m.group(1).strip().strip("'").strip('"'))
    return names


def _setup(tmp_path, monkeypatch, sub, csvs, template_statements):
    base = tmp_path / sub
    base.mkdir()
    w, duckdb_path = _make_workspace(base, csvs)
    template = base / "template.duckdb"
    _make_template(template, template_statements)
    dmt_log = base / "dmt.log"
    dmt = _write_fake_dmt(base, dmt_log, template)
    repo_root = base / "repo"
    call_log = base / "llm_calls.log"
    _write_fake_llm_client(repo_root, call_log)
    monkeypatch.setenv(build_task.DMT_ENV, str(dmt))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return w, duckdb_path, repo_root, call_log


def test_ac_build_016_parties_resolved_across_tables(tmp_path, monkeypatch):
    w, duckdb_path, repo_root, call_log = _setup(
        tmp_path,
        monkeypatch,
        "parties",
        {
            "customers.csv": "customer_id,company\n1,ACME Corporation\n2,Globex Ltd\n",
            "accounts.csv": "account_id,company_name\n10,Acme Corp\n11,Initech\n",
        },
        [
            "CREATE TABLE main.customers (customer_id INTEGER, company VARCHAR)",
            "CREATE TABLE main.accounts (account_id INTEGER, company_name VARCHAR)",
            "CREATE TABLE main.party (party_id VARCHAR, kind VARCHAR, name VARCHAR, "
            "email VARCHAR, members BIGINT)",
            "CREATE TABLE main.party_member (member_kind VARCHAR, member_ref VARCHAR, "
            "party_id VARCHAR, source_id VARCHAR, name VARCHAR, email VARCHAR)",
        ],
    )

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    assert rc == 0

    names = _entity_names(w)
    assert len(names) == 4, names
    # The table entities come first (in table order), followed by party then party_member.
    assert set(names[:2]) == {"customers", "accounts"}, names
    assert names[2:] == ["party", "party_member"], names

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        org_rows = con.execute(
            "SELECT party_id, members FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        joined = [r for r in org_rows if str(r[1]) == "2"]
        assert len(joined) == 1, org_rows
        party_id = joined[0][0]
        member_sources = sorted(
            r[0]
            for r in con.execute(
                "SELECT source_id FROM main.party_member WHERE party_id = ?", [party_id]
            ).fetchall()
        )
    finally:
        con.close()
    assert member_sources == ["sources/accounts.csv", "sources/customers.csv"]

    # No model call was made.
    assert not call_log.exists() or call_log.read_text(encoding="utf-8") == ""
    llm_dir = w / ".factpull" / "llm"
    if llm_dir.exists():
        files = [os.path.join(d, f) for d, _, fs in os.walk(llm_dir) for f in fs]
        assert files == []


def test_ac_build_016_no_parties_no_party_tables(tmp_path, monkeypatch):
    w, duckdb_path, repo_root, call_log = _setup(
        tmp_path,
        monkeypatch,
        "noparties",
        {"t.csv": "id\n1\n"},
        ["CREATE TABLE main.t (id INTEGER)"],
    )

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    assert rc == 0
    assert _entity_names(w) == ["t"]