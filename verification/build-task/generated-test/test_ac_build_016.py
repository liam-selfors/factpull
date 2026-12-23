# hotdocs-criterion: sha256:f0845521954565168b86d0246faf281eff06852da84c132ee2f594b8661c1dec
import json
import os
import re
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in '\\'\"':\n"
        "                    path = path[1:-1]\n"
        "                break\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def _write_fake_llm_client(tmp_path):
    repo_root = tmp_path / "repo"
    d = repo_root / "gen" / "llm-client"
    d.mkdir(parents=True)
    call_log = tmp_path / "llm_calls.log"
    src = (
        "CALL_LOG = " + repr(str(call_log)) + "\n"
        "class LlmError(Exception):\n"
        "    def __init__(self, message='', category='other'):\n"
        "        super().__init__(message)\n"
        "        self.category = category\n"
        "def call(system, user, schema, *, model=None, cache_dir=None, **kwargs):\n"
        "    with open(CALL_LOG, 'a', encoding='utf-8') as f:\n"
        "        f.write('call\\n')\n"
        "    raise LlmError('no model call may be made in this test', 'other')\n"
    )
    (d / "llm_client.py").write_text(src, encoding="utf-8")
    return repo_root, call_log


def _make_workspace(tmp_path, sources):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in sources.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    return w, duckdb_path


def _make_template(tmp_path, statements):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for s in statements:
            con.execute(s)
    finally:
        con.close()


def _entity_names(w):
    text = (w / "model" / "models" / "factpull.yml").read_text(encoding="utf-8")
    names = []
    for m in re.finditer(r"^- name: (.+)$", text, re.MULTILINE):
        n = m.group(1).strip()
        if len(n) >= 2 and n[0] == n[-1] and n[0] in "'\"":
            n = n[1:-1]
        names.append(n)
    return names


def _llm_cache_files(w):
    d = w / ".factpull" / "llm"
    if not d.exists():
        return []
    return [p for p in d.rglob("*") if p.is_file()]


def test_tables_only_build_joins_parties_without_model_call(tmp_path, monkeypatch):
    dmt, dmt_log = _write_fake_dmt(tmp_path)
    repo_root, call_log = _write_fake_llm_client(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    _make_template(tmp_path, [
        "CREATE TABLE main.customers (customer_id INTEGER, company VARCHAR)",
        "CREATE TABLE main.accounts (account_id INTEGER, company_name VARCHAR)",
        "CREATE TABLE main.party (party_id VARCHAR, kind VARCHAR, name VARCHAR, email VARCHAR, members BIGINT)",
        "CREATE TABLE main.party_member (member_kind VARCHAR, member_ref VARCHAR, party_id VARCHAR, "
        "source_id VARCHAR, name VARCHAR, email VARCHAR)",
    ])
    w, duckdb_path = _make_workspace(tmp_path, {
        "customers.csv": "customer_id,company\n1,ACME Corporation\n2,Globex Ltd\n",
        "accounts.csv": "account_id,company_name\n10,Acme Corp\n11,Initech\n",
    })

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    assert rc == 0

    assert _entity_names(w) == ["accounts", "customers", "party", "party_member"]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT party_id FROM main.party WHERE kind = 'organization' AND CAST(members AS VARCHAR) = '2'"
        ).fetchall()
        assert len(rows) == 1
        party_id = rows[0][0]
        member_sources = sorted(
            r[0] for r in con.execute(
                "SELECT source_id FROM main.party_member WHERE party_id = ?", [party_id]
            ).fetchall()
        )
    finally:
        con.close()
    assert member_sources == ["sources/accounts.csv", "sources/customers.csv"]

    assert not call_log.exists()
    assert _llm_cache_files(w) == []


def test_tables_without_parties_add_no_party_tables(tmp_path, monkeypatch):
    dmt, dmt_log = _write_fake_dmt(tmp_path)
    repo_root, call_log = _write_fake_llm_client(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    _make_template(tmp_path, ["CREATE TABLE main.t (id INTEGER)"])
    w, duckdb_path = _make_workspace(tmp_path, {"t.csv": "id\n1\n"})

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    assert rc == 0
    assert _entity_names(w) == ["t"]
    assert not call_log.exists()