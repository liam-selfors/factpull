# hotdocs-criterion: sha256:d61ffd949dc950a753673e5d2a37f66851b377c1ee68b670bad364019311f13d
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_fake_llm_client(repo_root, log_path):
    d = os.path.join(repo_root, "gen", "llm-client")
    os.makedirs(d, exist_ok=True)
    src = (
        "LOG = " + repr(log_path) + "\n"
        "\n"
        "class LlmError(Exception):\n"
        "    def __init__(self, message='', category='unknown'):\n"
        "        super().__init__(message)\n"
        "        self.category = category\n"
        "\n"
        "def _log(what):\n"
        "    with open(LOG, 'a', encoding='utf-8') as f:\n"
        "        f.write(what + '\\n')\n"
        "\n"
        "def call(*args, **kwargs):\n"
        "    _log('call')\n"
        "    raise LlmError('no model call expected', 'test')\n"
        "\n"
        "def reset_usage():\n"
        "    return None\n"
        "\n"
        "def usage_totals():\n"
        "    return {'calls': 0, 'cached': 0, 'uncached': 0, 'cache_write': 0,\n"
        "            'cache_read': 0, 'output': 0, 'unrecorded': 0}\n"
    )
    with open(os.path.join(d, "llm_client.py"), "w", encoding="utf-8") as f:
        f.write(src)


def write_fake_dmt(tmp_path, log_path, template_path):
    path = os.path.join(str(tmp_path), "fake_dmt.py")
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template_path) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip()\n"
        "                break\n"
        "    if target is not None:\n"
        "        if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):\n"
        "            target = target[1:-1]\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def make_workspace(tmp_path, sources):
    w = os.path.join(str(tmp_path), "w")
    os.makedirs(os.path.join(w, "sources"), exist_ok=True)
    duckdb_path = os.path.join(str(tmp_path), "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    with open(os.path.join(w, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write(toml)
    for name, text in sources.items():
        with open(os.path.join(w, "sources", name), "wb") as f:
            f.write(text.encode("utf-8"))
    return w, duckdb_path


def make_template(tmp_path, statements):
    path = os.path.join(str(tmp_path), "template.duckdb")
    con = duckdb.connect(path)
    try:
        for s in statements:
            con.execute(s)
    finally:
        con.close()
    return path


def entity_names(w):
    path = os.path.join(w, "model", "models", "factpull.yml")
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    names = []
    for line in lines:
        if line.startswith("- name: "):
            v = line[len("- name: "):].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                v = v[1:-1]
            names.append(v)
    return names


def setup_env(tmp_path, monkeypatch):
    dmt_log = os.path.join(str(tmp_path), "dmt.log")
    llm_log = os.path.join(str(tmp_path), "llm.log")
    template = os.path.join(str(tmp_path), "template.duckdb")
    dmt = write_fake_dmt(tmp_path, dmt_log, template)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    repo_root = os.path.join(str(tmp_path), "repo")
    write_fake_llm_client(repo_root, llm_log)
    monkeypatch.chdir(str(tmp_path))
    return repo_root, llm_log, dmt_log


def test_tables_only_build_resolves_parties_without_model(tmp_path, monkeypatch):
    repo_root, llm_log, dmt_log = setup_env(tmp_path, monkeypatch)
    make_template(tmp_path, [
        "CREATE TABLE main.customers (customer_id INTEGER, company VARCHAR)",
        "CREATE TABLE main.accounts (account_id INTEGER, company_name VARCHAR)",
        "CREATE TABLE main.party (party_id VARCHAR, kind VARCHAR, name VARCHAR, email VARCHAR, members BIGINT)",
        "CREATE TABLE main.party_member (member_kind VARCHAR, member_ref VARCHAR, party_id VARCHAR, "
        "source_id VARCHAR, name VARCHAR, email VARCHAR)",
    ])
    w, duckdb_path = make_workspace(tmp_path, {
        "customers.csv": "customer_id,company\n1,ACME Corporation\n2,Globex Ltd\n",
        "accounts.csv": "account_id,company_name\n10,Acme Corp\n11,Initech\n",
    })

    rc = build_task.main(["build", "--workspace", w], repo_root=repo_root)
    assert rc == 0

    assert entity_names(w) == ["accounts", "customers", "party", "party_member"]

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        orgs = con.execute(
            "SELECT party_id, members FROM main.party WHERE kind = 'organization' AND members = 2"
        ).fetchall()
        assert len(orgs) == 1
        assert str(orgs[0][1]) == "2"
        pid = orgs[0][0]
        member_sources = sorted(
            r[0] for r in con.execute(
                "SELECT source_id FROM main.party_member WHERE party_id = ?", [pid]
            ).fetchall()
        )
    finally:
        con.close()
    assert member_sources == ["sources/accounts.csv", "sources/customers.csv"]

    assert not os.path.exists(llm_log)


def test_tables_only_build_without_parties_adds_no_party_tables(tmp_path, monkeypatch):
    repo_root, llm_log, dmt_log = setup_env(tmp_path, monkeypatch)
    make_template(tmp_path, ["CREATE TABLE main.t (id INTEGER)"])
    w, duckdb_path = make_workspace(tmp_path, {"t.csv": "id\n1\n"})

    rc = build_task.main(["build", "--workspace", w], repo_root=repo_root)
    assert rc == 0
    assert entity_names(w) == ["t"]
    assert not os.path.exists(llm_log)