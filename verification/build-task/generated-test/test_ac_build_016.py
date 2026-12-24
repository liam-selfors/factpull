# hotdocs-criterion: sha256:30bad531d0678212f52238f735bac6954787b9722e8ad033e86b023d23d52373
import json
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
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
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        "                    path = path[1:-1]\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _write_fake_llm_client(tmp_path):
    root = tmp_path / "repo_root"
    d = root / "gen" / "llm-client"
    d.mkdir(parents=True)
    log = tmp_path / "llm_calls.log"
    src = (
        "LOG = " + repr(str(log)) + "\n"
        "\n"
        "class LlmError(Exception):\n"
        "    category = 'fake'\n"
        "\n"
        "def call(system, user, schema, *args, model=None, cache_dir=None, **kwargs):\n"
        "    with open(LOG, 'a', encoding='utf-8') as f:\n"
        "        f.write('call\\n')\n"
        "    raise LlmError('fake model call')\n"
        "\n"
        "def reset_usage():\n"
        "    return None\n"
        "\n"
        "def usage_totals():\n"
        "    return {'calls': 0, 'cached': 0, 'uncached': 0, 'cache_write': 0,\n"
        "            'cache_read': 0, 'output': 0, 'unrecorded': 0}\n"
    )
    (d / "llm_client.py").write_text(src, encoding="utf-8")
    return root, log


def _make_workspace(tmp_path, sources):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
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
    for line in text.splitlines():
        if line.startswith("- name: "):
            v = line[len("- name: "):].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                v = v[1:-1]
            names.append(v)
    return names


def test_ac_build_016_tables_only_parties_without_model(tmp_path, monkeypatch):
    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    repo_root, llm_log = _write_fake_llm_client(tmp_path)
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
        parties = con.execute("SELECT party_id, kind, members FROM main.party").fetchall()
        orgs2 = [p for p in parties if p[1] == "organization" and str(p[2]) == "2"]
        assert len(orgs2) == 1
        pid = orgs2[0][0]
        members = con.execute(
            "SELECT source_id FROM main.party_member WHERE party_id = ?", [pid]
        ).fetchall()
    finally:
        con.close()
    assert sorted(m[0] for m in members) == ["sources/accounts.csv", "sources/customers.csv"]

    calls = llm_log.read_text(encoding="utf-8").splitlines() if llm_log.exists() else []
    assert calls == []


def test_ac_build_016_single_table_no_party(tmp_path, monkeypatch):
    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    repo_root, llm_log = _write_fake_llm_client(tmp_path)
    _make_template(tmp_path, ["CREATE TABLE main.t (id INTEGER)"])
    w, duckdb_path = _make_workspace(tmp_path, {"t.csv": "id\n1\n"})

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    assert rc == 0
    assert _entity_names(w) == ["t"]