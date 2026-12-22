# hotdocs-criterion: sha256:48608b25f9a553e480fe84a7cc8be4e468630a3d26005f447d497b88dc888ffe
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
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml') as pf:\n"
        "        for line in pf:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        "                    path = path[1:-1]\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w') as pj:\n"
        "        pj.write('{\"steps\": []}')\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src)
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path, template


def _write_fake_llm_client(tmp_path):
    repo = tmp_path / "repo"
    d = repo / "gen" / "llm-client"
    d.mkdir(parents=True)
    call_log = tmp_path / "llm_calls.log"
    src = (
        "class LlmError(Exception):\n"
        "    def __init__(self, message='', category='other'):\n"
        "        super().__init__(message)\n"
        "        self.category = category\n"
        "        self.message = message\n"
        "\n"
        "def call(*args, **kwargs):\n"
        "    with open(" + repr(str(call_log)) + ", 'a') as f:\n"
        "        f.write('call\\n')\n"
        "    raise LlmError('no model call expected', 'other')\n"
    )
    (d / "llm_client.py").write_text(src)
    return repo, call_log


def _make_workspace(tmp_path, sources):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = w / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml)
    for name, text in sources.items():
        (w / "sources" / name).write_bytes(text.encode("utf-8"))
    return w, duckdb_path


def _make_template(template, statements):
    con = duckdb.connect(str(template))
    try:
        for s in statements:
            con.execute(s)
    finally:
        con.close()


def _entity_names(w):
    text = (w / "model" / "models" / "factpull.yml").read_text(encoding="utf-8")
    names = []
    for line in text.splitlines():
        m = re.match(r"^- name: (.*)$", line)
        if m:
            v = m.group(1).strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                v = v[1:-1]
            names.append(v)
    return names


def _llm_cache_files(w):
    d = w / ".factpull" / "llm"
    if not d.exists():
        return []
    out = []
    for root, _dirs, files in os.walk(d):
        out.extend(os.path.join(root, f) for f in files)
    return out


def test_ac_build_016_parties_resolved_across_tables(tmp_path, monkeypatch):
    script, _log, template = _write_fake_dmt(tmp_path)
    repo, call_log = _write_fake_llm_client(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    w, duckdb_path = _make_workspace(
        tmp_path,
        {
            "customers.csv": "customer_id,company\n1,ACME Corporation\n2,Globex Ltd\n",
            "accounts.csv": "account_id,company_name\n10,Acme Corp\n11,Initech\n",
        },
    )
    _make_template(
        template,
        [
            "CREATE TABLE main.customers (customer_id INTEGER, company VARCHAR)",
            "CREATE TABLE main.accounts (account_id INTEGER, company_name VARCHAR)",
            "CREATE TABLE main.party (party_id VARCHAR, kind VARCHAR, name VARCHAR, "
            "email VARCHAR, members BIGINT)",
            "CREATE TABLE main.party_member (member_kind VARCHAR, member_ref VARCHAR, "
            "party_id VARCHAR, source_id VARCHAR, name VARCHAR, email VARCHAR)",
        ],
    )

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo))
    assert rc == 0

    assert _entity_names(w) == ["accounts", "customers", "party", "party_member"]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        party_rows = con.execute(
            "SELECT party_id, kind, members FROM main.party"
        ).fetchall()
        two = [r for r in party_rows if r[1] == "organization" and str(r[2]) == "2"]
        assert len(two) == 1, party_rows
        pid = two[0][0]
        member_sources = con.execute(
            "SELECT source_id FROM main.party_member WHERE party_id = ?", [pid]
        ).fetchall()
    finally:
        con.close()
    assert sorted(r[0] for r in member_sources) == [
        "sources/accounts.csv",
        "sources/customers.csv",
    ]

    assert not call_log.exists()
    assert _llm_cache_files(w) == []


def test_ac_build_016_no_party_tables_without_parties(tmp_path, monkeypatch):
    script, _log, template = _write_fake_dmt(tmp_path)
    repo, call_log = _write_fake_llm_client(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    w, _duckdb_path = _make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    _make_template(template, ["CREATE TABLE main.t (id INTEGER)"])

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo))
    assert rc == 0
    assert _entity_names(w) == ["t"]
    assert not call_log.exists()