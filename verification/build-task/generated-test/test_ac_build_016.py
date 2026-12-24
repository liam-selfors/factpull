# hotdocs-criterion: sha256:c8877677240a8e9faa1e3a5a2cb37264eaec68399c1a000eeac8b3079345bd77
import os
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
        "    path = None",
        "    with open('profiles.yml', encoding='utf-8') as fh:",
        "        for line in fh:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[len('path:'):].strip()",
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):",
        "                    v = v[1:-1]",
        "                path = v",
        "    if path:",
        "        shutil.copyfile(TEMPLATE, path)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script)


def _write_fake_llm_client(repo_root, call_log):
    d = repo_root / "gen" / "llm-client"
    d.mkdir(parents=True, exist_ok=True)
    lines = [
        "CALL_LOG = " + repr(str(call_log)),
        "",
        "class LlmError(Exception):",
        "    def __init__(self, message='', category='unknown'):",
        "        super().__init__(message)",
        "        self.category = category",
        "",
        "def call(system, user, schema, *args, model=None, cache_dir=None, **kwargs):",
        "    with open(CALL_LOG, 'a', encoding='utf-8') as f:",
        "        f.write('call\\n')",
        "    raise LlmError('no model call expected in this test', 'test')",
        "",
        "def reset_usage():",
        "    return None",
        "",
        "def usage_totals():",
        "    return {'calls': 0, 'cached': 0, 'uncached': 0, 'cache_write': 0,",
        "            'cache_read': 0, 'output': 0, 'unrecorded': 0}",
    ]
    (d / "llm_client.py").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _make_template(tmp_path, statements):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for s in statements:
            con.execute(s)
    finally:
        con.close()


def _make_workspace(tmp_path, sources):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "api_key_env = \"FACTPULL_TEST_NO_SUCH_KEY\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in sources.items():
        (w / "sources" / name).write_bytes(text.encode("utf-8"))
    return w, duckdb_path


def _entity_names(w):
    text = (w / "model" / "models" / "factpull.yml").read_text(encoding="utf-8")
    names = []
    for line in text.splitlines():
        if line.startswith("- name:"):
            v = line[len("- name:"):].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                v = v[1:-1]
            names.append(v)
    return names


def _run(tmp_path, monkeypatch, w):
    repo_root = tmp_path / "repo"
    call_log = tmp_path / "llm_calls.log"
    _write_fake_llm_client(repo_root, call_log)
    monkeypatch.setenv("FACTPULL_DMT", _write_fake_dmt(tmp_path))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("FACTPULL_TEST_NO_SUCH_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    saved = sys.modules.get("llm_client")
    try:
        rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    finally:
        if saved is not None:
            sys.modules["llm_client"] = saved
        else:
            sys.modules.pop("llm_client", None)
    return rc, call_log


def _no_model_call(w, call_log):
    assert not call_log.exists() or call_log.read_text(encoding="utf-8") == ""
    llm_dir = w / ".factpull" / "llm"
    if llm_dir.exists():
        files = [os.path.join(r, f) for r, _, fs in os.walk(llm_dir) for f in fs]
        assert files == []


def test_tables_only_build_resolves_parties_without_model(tmp_path, monkeypatch):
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

    rc, call_log = _run(tmp_path, monkeypatch, w)

    assert rc == 0
    assert _entity_names(w) == ["accounts", "customers", "party", "party_member"]

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT party_id, kind, CAST(members AS VARCHAR) FROM main.party"
        ).fetchall()
        matching = [r for r in rows if r[1] == "organization" and r[2] == "2"]
        assert len(matching) == 1
        party_id = matching[0][0]
        source_ids = [
            r[0] for r in con.execute(
                "SELECT source_id FROM main.party_member WHERE party_id = ? ORDER BY source_id",
                [party_id],
            ).fetchall()
        ]
    finally:
        con.close()
    assert source_ids == ["sources/accounts.csv", "sources/customers.csv"]

    _no_model_call(w, call_log)


def test_tables_without_parties_add_no_party_tables(tmp_path, monkeypatch):
    _make_template(tmp_path, ["CREATE TABLE main.t (id INTEGER)"])
    w, _ = _make_workspace(tmp_path, {"t.csv": "id\n1\n"})

    rc, call_log = _run(tmp_path, monkeypatch, w)

    assert rc == 0
    assert _entity_names(w) == ["t"]
    _no_model_call(w, call_log)