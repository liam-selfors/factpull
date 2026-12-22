# hotdocs-criterion: sha256:a046481b7e52606d0ee2d8e12e4de3b16fa0ada9db55372f9bdb534dad5fdcd2
import os
import stat
import sys

import pytest

import build_task

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "log = " + repr(str(log)),
        "template = " + repr(str(template)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(log, 'a') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(template):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip().strip('\"').strip(\"'\")",
        "    if target:",
        "        shutil.copyfile(template, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script.write_text("\n".join(lines), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log


def _make_workspace(tmp_path, sources):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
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
            value = line[len("- name: "):].strip().strip('"').strip("'")
            names.append(value)
    return names


def _llm_files(w):
    llm = w / ".factpull" / "llm"
    found = []
    if llm.exists():
        for root, _dirs, files in os.walk(llm):
            found.extend(files)
    return found


def test_build_resolves_parties_across_tables(tmp_path, monkeypatch):
    script, log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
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
    w, duckdb_path = _make_workspace(
        tmp_path,
        {
            "customers.csv": "customer_id,company\n1,ACME Corporation\n2,Globex Ltd\n",
            "accounts.csv": "account_id,company_name\n10,Acme Corp\n11,Initech\n",
        },
    )

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    assert _entity_names(w) == ["accounts", "customers", "party", "party_member"]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        org_rows = con.execute(
            "SELECT party_id, members FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        two = [r for r in org_rows if str(r[1]) == "2"]
        assert len(two) == 1
        party_id = two[0][0]
        source_ids = sorted(
            r[0]
            for r in con.execute(
                "SELECT source_id FROM main.party_member WHERE party_id = ?",
                [party_id],
            ).fetchall()
        )
    finally:
        con.close()
    assert source_ids == ["sources/accounts.csv", "sources/customers.csv"]

    # No model call: provider is "none", no API key, and nothing was cached.
    assert _llm_files(w) == []


def test_build_without_parties_adds_no_party_tables(tmp_path, monkeypatch):
    script, log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    _make_template(tmp_path, ["CREATE TABLE main.t (id INTEGER)"])
    w, duckdb_path = _make_workspace(tmp_path, {"t.csv": "id\n1\n"})

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    assert _entity_names(w) == ["t"]