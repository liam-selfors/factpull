# hotdocs-criterion: sha256:10aa6bdfbe874257a50c75ba5b3b5f3eb221e5c38423cf8b545f984ebdec1aee
import json
import os
import stat
import sys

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
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\\'', '\"'):\n"
        "                    path = path[1:-1]\n"
        "                break\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log


def _write_fake_llm_client(tmp_path):
    repo_root = tmp_path / "repo"
    d = repo_root / "gen" / "llm-client"
    d.mkdir(parents=True)
    log = tmp_path / "llm_calls.log"
    src = (
        "LOG = " + repr(str(log)) + "\n"
        "\n"
        "class LlmError(Exception):\n"
        "    def __init__(self, message='', category='error'):\n"
        "        super().__init__(message)\n"
        "        self.category = category\n"
        "        self.message = message\n"
        "\n"
        "def call(system, user, schema, *, model, cache_dir=None, **kwargs):\n"
        "    with open(LOG, 'a', encoding='utf-8') as f:\n"
        "        f.write('call ' + repr(model) + '\\n')\n"
        "    raise LlmError('no model call expected', 'unexpected')\n"
    )
    (d / "llm_client.py").write_text(src, encoding="utf-8")
    return repo_root, log


def _make_workspace(tmp_path, sources):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    db = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(db)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in sources.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    return w, db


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


def _setup_env(monkeypatch, tmp_path):
    script, dmt_log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    repo_root, llm_log = _write_fake_llm_client(tmp_path)
    return dmt_log, repo_root, llm_log


def test_ac_build_016_tables_only_build_resolves_parties_without_model(tmp_path, monkeypatch):
    dmt_log, repo_root, llm_log = _setup_env(monkeypatch, tmp_path)
    w, db = _make_workspace(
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

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    assert rc == 0

    assert _entity_names(w) == ["accounts", "customers", "party", "party_member"]

    con = duckdb.connect(str(db), read_only=True)
    try:
        parties = con.execute(
            "SELECT party_id, kind, members FROM main.party"
        ).fetchall()
        orgs_two = [p for p in parties if p[1] == "organization" and int(p[2]) == 2]
        assert len(orgs_two) == 1, parties
        pid = orgs_two[0][0]
        member_sources = sorted(
            r[0]
            for r in con.execute(
                "SELECT source_id FROM main.party_member WHERE party_id = ?", [pid]
            ).fetchall()
        )
    finally:
        con.close()
    assert member_sources == ["sources/accounts.csv", "sources/customers.csv"]

    assert not llm_log.exists(), llm_log.read_text(encoding="utf-8")
    llm_cache = w / ".factpull" / "llm"
    if llm_cache.exists():
        files = [os.path.join(r, f) for r, _, fs in os.walk(llm_cache) for f in fs]
        assert files == []


def test_ac_build_016_tables_without_parties_add_no_party_tables(tmp_path, monkeypatch):
    dmt_log, repo_root, llm_log = _setup_env(monkeypatch, tmp_path)
    w, db = _make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    _make_template(tmp_path, ["CREATE TABLE main.t (id INTEGER)"])

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    assert rc == 0
    assert _entity_names(w) == ["t"]
    assert not llm_log.exists()