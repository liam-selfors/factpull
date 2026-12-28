# hotdocs-criterion: sha256:d14abf40e90f6193f72ffbfb2526f0aa171fff046826f8e71249fa4320eac1da
import json
import os
import re
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(log_path),
        "TEMPLATE = " + repr(template),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip()",
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):",
        "                    target = target[1:-1]",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return str(script)


def _write_fake_llm_client(repo_root, log_path):
    base = repo_root / "gen" / "llm-client"
    base.mkdir(parents=True, exist_ok=True)
    lines = [
        "LOG = " + repr(str(log_path)),
        "",
        "",
        "class LlmError(Exception):",
        "    def __init__(self, message='', category='other'):",
        "        super().__init__(message)",
        "        self.category = category",
        "",
        "",
        "def call(system, user, schema, *, model=None, cache_dir=None, **kwargs):",
        "    with open(LOG, 'a', encoding='utf-8') as f:",
        "        f.write('call ' + repr(model) + '\\n')",
        "    raise LlmError('no model call expected', 'other')",
        "",
        "",
        "def reset_usage():",
        "    return None",
        "",
        "",
        "def usage_totals():",
        "    return {'calls': 0, 'cached': 0, 'uncached': 0, 'cache_write': 0,",
        "            'cache_read': 0, 'output': 0, 'unrecorded': 0}",
    ]
    (base / "llm_client.py").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _make_workspace(tmp_path, sources):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in sources.items():
        (w / "sources" / name).write_bytes(text.encode("utf-8"))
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
        if len(n) >= 2 and n[0] == n[-1] and n[0] in ("'", '"'):
            n = n[1:-1]
        names.append(n)
    return names


def _setup_env(tmp_path, monkeypatch):
    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    repo_root = tmp_path / "repo"
    llm_log = tmp_path / "llm.log"
    _write_fake_llm_client(repo_root, llm_log)
    return str(repo_root), llm_log


def test_tables_only_build_resolves_parties_without_model(tmp_path, monkeypatch):
    repo_root, llm_log = _setup_env(tmp_path, monkeypatch)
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

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)

    assert rc == 0
    assert _entity_names(w) == ["accounts", "customers", "party", "party_member"]

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        orgs = con.execute(
            "SELECT party_id, members FROM main.party WHERE kind = 'organization' "
            "AND CAST(members AS VARCHAR) = '2'"
        ).fetchall()
        assert len(orgs) == 1
        party_id = orgs[0][0]
        assert str(orgs[0][1]) == "2"
        source_ids = sorted(
            r[0]
            for r in con.execute(
                "SELECT source_id FROM main.party_member WHERE party_id = ?", [party_id]
            ).fetchall()
        )
    finally:
        con.close()
    assert source_ids == ["sources/accounts.csv", "sources/customers.csv"]

    calls = llm_log.read_text(encoding="utf-8") if llm_log.exists() else ""
    assert calls.strip() == ""


def test_tables_without_parties_add_no_party_tables(tmp_path, monkeypatch):
    repo_root, llm_log = _setup_env(tmp_path, monkeypatch)
    w, duckdb_path = _make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    _make_template(tmp_path, ["CREATE TABLE main.t (id INTEGER)"])

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)

    assert rc == 0
    assert _entity_names(w) == ["t"]