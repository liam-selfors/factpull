# hotdocs-criterion: sha256:4c5aca82ac0191d8987ea89785db90605cf14dcd3f31518de7202cda6fb2b6fa
"""CS-FACT-003: two tables naming one organization differently give one party.

With the model provider set to "none", the real readers, pipelines and party
resolver, and the real dmt command, "factpull build" exits 0, the "party"
table holds exactly one "organization" row with 2 members, and the
"party_member" table links it to one row of each source.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path

import pytest

import claim_identity


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def gen_dir():
    return next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    base = gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    assert path.is_file(), "missing " + str(path)
    return load_module(str(path), module_name)


def config_with_provider_none(text):
    pattern = re.compile(r'^(\s*provider\s*=\s*)("[^"]*"|\'[^\']*\')(.*)$', re.MULTILINE)
    if pattern.search(text):
        return pattern.sub(lambda m: m.group(1) + '"none"' + m.group(3), text, count=1)
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == "[model]":
            lines.insert(i + 1, 'provider = "none"')
            return "\n".join(lines) + "\n"
    return text.rstrip("\n") + '\n\n[model]\nprovider = "none"\n'


def test_cs_fact_003_one_organization_party_from_two_tables(tmp_path, monkeypatch):
    # The real dmt command beside the running interpreter; links not resolved.
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt command is missing: " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    repo_root = str(gen_dir().parent)
    fp_config = load_dependency("fp-config")
    build_task = load_dependency("build-task")

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (workspace / "factpull.toml").write_text(
        config_with_provider_none(fp_config.default_config_text()), encoding="utf-8"
    )
    (sources / "customers.csv").write_text(
        "customer_id,company\n1,ACME Corporation\n", encoding="utf-8"
    )
    (sources / "accounts.csv").write_text(
        "account_id,company_name\n1,Acme Corp\n", encoding="utf-8"
    )
    assert sorted(os.listdir(str(sources))) == ["accounts.csv", "customers.csv"]

    monkeypatch.chdir(str(workspace))
    try:
        code = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    except SystemExit as exc:
        code = exc.code
    if code is None:
        code = 0
    assert code == 0

    config = fp_config.load_config(str(workspace))
    db_path = str(field(field(config, "output"), "duckdb_path"))
    if not os.path.isabs(db_path):
        db_path = os.path.join(str(workspace), db_path)
    assert os.path.isfile(db_path), "no database at " + db_path

    import duckdb

    con = duckdb.connect(db_path, read_only=True)
    try:
        orgs = con.execute(
            "SELECT party_id, members FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        assert len(orgs) == 1, orgs
        party_id, members = orgs[0]
        assert int(str(members)) == 2

        rows = con.execute(
            "SELECT member_kind, member_ref, source_id FROM main.party_member WHERE party_id = ?",
            [party_id],
        ).fetchall()
    finally:
        con.close()

    table_rows = [r for r in rows if r[0] == "table_row"]
    by_source = {}
    for r in table_rows:
        by_source.setdefault(r[2], []).append(r)
    assert len(by_source.get("sources/customers.csv", [])) == 1, rows
    assert len(by_source.get("sources/accounts.csv", [])) == 1, rows
    assert len(rows) == 2, rows