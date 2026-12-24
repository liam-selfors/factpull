# hotdocs-criterion: sha256:6575208d9578192adf7d215811a61f3bce50308f606544f09af0e0f8cd72ac17
"""AC-BUILD-016: a tables-only build resolves parties across tables without a model call."""

import os
import stat
import sys

import duckdb
import pytest

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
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
    return str(script), log_path


def _write_fake_llm_client(repo_root, call_log):
    d = repo_root / "gen" / "llm-client"
    d.mkdir(parents=True, exist_ok=True)
    src = (
        "CALL_LOG = " + repr(call_log) + "\n"
        "\n"
        "class LlmError(Exception):\n"
        "    def __init__(self, message='', category='unknown'):\n"
        "        super().__init__(message)\n"
        "        self.category = category\n"
        "\n"
        "def call(prompt, text, schema, *, model=None, cache_dir=None, **kwargs):\n"
        "    with open(CALL_LOG, 'a', encoding='utf-8') as f:\n"
        "        f.write('call ' + repr(model) + '\\n')\n"
        "    raise LlmError('no model call expected', 'unexpected')\n"
    )
    (d / "llm_client.py").write_text(src, encoding="utf-8")


def _make_workspace(tmp_path, sources):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [" + repr("sources") + "]\n"
        "\n"
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "api_key_env = " + repr("FACTPULL_TEST_NO_SUCH_KEY") + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in sources.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    return w, duckdb_path


def _make_template(tmp_path, ddl):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for stmt in ddl:
            con.execute(stmt)
    finally:
        con.close()


def _entity_names(w):
    path = w / "model" / "models" / "factpull.yml"
    assert path.is_file(), "model file not written: " + str(path)
    names = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("- name:"):
            v = line[len("- name:"):].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            names.append(v)
    return names


@pytest.fixture
def env(tmp_path, monkeypatch):
    script, dmt_log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", script)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("FACTPULL_TEST_NO_SUCH_KEY", raising=False)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    call_log = str(tmp_path / "llm_calls.log")
    _write_fake_llm_client(repo_root, call_log)
    monkeypatch.delitem(sys.modules, "llm_client", raising=False)
    monkeypatch.chdir(tmp_path)
    return {"repo_root": str(repo_root), "call_log": call_log, "dmt_log": dmt_log}


def test_parties_resolved_across_tables_without_model(tmp_path, env):
    w, duckdb_path = _make_workspace(
        tmp_path,
        {
            "customers.csv": "customer_id,company\n1,ACME Corporation\n2,Globex Ltd\n",
            "accounts.csv": "account_id,company_name\n10,Acme Corp\n11,Initech\n",
        },
    )
    _make_template(
        tmp_path,
        [
            "CREATE TABLE main.customers (customer_id INTEGER, company VARCHAR)",
            "CREATE TABLE main.accounts (account_id INTEGER, company_name VARCHAR)",
            "CREATE TABLE main.party (party_id VARCHAR, kind VARCHAR, name VARCHAR, "
            "email VARCHAR, members BIGINT)",
            "CREATE TABLE main.party_member (member_kind VARCHAR, member_ref VARCHAR, "
            "party_id VARCHAR, source_id VARCHAR, name VARCHAR, email VARCHAR)",
        ],
    )

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=env["repo_root"])
    assert rc == 0

    assert _entity_names(w) == ["accounts", "customers", "party", "party_member"]

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        orgs = con.execute(
            "SELECT party_id, CAST(members AS VARCHAR) FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        joined = [r for r in orgs if r[1] == "2"]
        assert len(joined) == 1, orgs
        party_id = joined[0][0]
        members = con.execute(
            "SELECT source_id FROM main.party_member WHERE party_id = ?", [party_id]
        ).fetchall()
    finally:
        con.close()
    assert sorted(r[0] for r in members) == ["sources/accounts.csv", "sources/customers.csv"]

    assert not os.path.exists(env["call_log"]), "a model call was made"


def test_single_table_without_parties(tmp_path, env):
    w, duckdb_path = _make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    _make_template(tmp_path, ["CREATE TABLE main.t (id INTEGER)"])

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=env["repo_root"])
    assert rc == 0

    assert _entity_names(w) == ["t"]
    assert not os.path.exists(env["call_log"]), "a model call was made"