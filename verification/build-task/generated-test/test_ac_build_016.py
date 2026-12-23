# hotdocs-criterion: sha256:28b2259bab912bdf3436523872c07b2e32a93108e1e4b221ada6e3b32956474a
import json
import os
import stat
import sys

import duckdb
import pytest

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FAKE_DMT_BODY = (
    "import os\n"
    "import shutil\n"
    "import sys\n"
    "\n"
    "def profile_path():\n"
    "    with open(os.path.join(os.getcwd(), 'profiles.yml'), encoding='utf-8') as f:\n"
    "        for line in f:\n"
    "            s = line.strip()\n"
    "            if s.startswith('path:'):\n"
    "                v = s[len('path:'):].strip()\n"
    "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
    "                    v = v[1:-1]\n"
    "                return v\n"
    "    return None\n"
    "\n"
    "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    "with open(LOG, 'a', encoding='utf-8') as f:\n"
    "    f.write(arg + '\\n')\n"
    "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
    "    p = profile_path()\n"
    "    if p:\n"
    "        shutil.copyfile(TEMPLATE, p)\n"
    "if arg == 'test':\n"
    "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    "sys.exit(0)\n"
)


FAKE_LLM_BODY = (
    "class LlmError(Exception):\n"
    "    def __init__(self, category='error', message=''):\n"
    "        super().__init__(message)\n"
    "        self.category = category\n"
    "        self.message = message\n"
    "\n"
    "def call(system, user, schema, *args, model=None, cache_dir=None, **kwargs):\n"
    "    with open(CALL_LOG, 'a', encoding='utf-8') as f:\n"
    "        f.write('call\\n')\n"
    "    raise LlmError('fake', 'no model call is allowed in this test')\n"
)


def write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        + "LOG = " + repr(str(log)) + "\n"
        + "TEMPLATE = " + repr(str(template)) + "\n"
        + FAKE_DMT_BODY
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log


def write_fake_llm(tmp_path):
    repo_root = tmp_path / "fake_repo"
    d = repo_root / "gen" / "llm-client"
    d.mkdir(parents=True)
    call_log = tmp_path / "llm_calls.log"
    src = "CALL_LOG = " + repr(str(call_log)) + "\n" + FAKE_LLM_BODY
    (d / "llm_client.py").write_text(src, encoding="utf-8")
    return repo_root, call_log


def make_workspace(tmp_path, sources):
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


def make_template(tmp_path, statements):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for s in statements:
            con.execute(s)
    finally:
        con.close()


def entity_names(w):
    text = (w / "model" / "models" / "factpull.yml").read_text(encoding="utf-8")
    names = []
    for line in text.splitlines():
        if line.startswith("- name: "):
            v = line[len("- name: "):].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                v = v[1:-1]
            names.append(v)
    return names


@pytest.fixture
def env(tmp_path, monkeypatch):
    script, log = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    repo_root, call_log = write_fake_llm(tmp_path)
    saved = sys.modules.get("llm_client", None)
    had = "llm_client" in sys.modules
    yield repo_root, call_log
    if had:
        sys.modules["llm_client"] = saved
    else:
        sys.modules.pop("llm_client", None)


def test_tables_only_build_resolves_parties_without_model(tmp_path, env):
    repo_root, call_log = env
    w, db = make_workspace(
        tmp_path,
        {
            "customers.csv": "customer_id,company\n1,ACME Corporation\n2,Globex Ltd\n",
            "accounts.csv": "account_id,company_name\n10,Acme Corp\n11,Initech\n",
        },
    )
    make_template(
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

    assert entity_names(w) == ["accounts", "customers", "party", "party_member"]

    con = duckdb.connect(str(db), read_only=True)
    try:
        orgs = con.execute(
            "SELECT party_id, members FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        two = [r for r in orgs if str(r[1]) == "2"]
        assert len(two) == 1
        party_id = two[0][0]
        srcs = sorted(
            r[0]
            for r in con.execute(
                "SELECT source_id FROM main.party_member WHERE party_id = ?", [party_id]
            ).fetchall()
        )
        assert srcs == ["sources/accounts.csv", "sources/customers.csv"]
    finally:
        con.close()

    calls = call_log.read_text(encoding="utf-8") if call_log.exists() else ""
    assert calls == ""
    llm_dir = w / ".factpull" / "llm"
    if llm_dir.exists():
        files = [os.path.join(r, f) for r, _, fs in os.walk(llm_dir) for f in fs]
        assert files == []


def test_tables_without_parties_add_no_party_tables(tmp_path, env):
    repo_root, call_log = env
    w, db = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    make_template(tmp_path, ["CREATE TABLE main.t (id INTEGER)"])

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    assert rc == 0
    assert entity_names(w) == ["t"]

    calls = call_log.read_text(encoding="utf-8") if call_log.exists() else ""
    assert calls == ""