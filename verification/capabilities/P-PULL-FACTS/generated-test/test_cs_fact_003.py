# hotdocs-criterion: sha256:403d6315df120c24cfecae65bc4173bc13275d2f5f114aa0dee0fd31558c6f4e
import importlib.util
import os
import re
import sys
from pathlib import Path

import pytest

import claim_identity
import claim_matcher
import conv_chunker
import conv_modeler
import conv_records
import conversation_pipeline
import correction_ledger
import cross_checker
import discrepancy_detector
import discrepancy_task
import eval_task
import fact_extractor
import fact_ledger
import fp_records
import ledger_modeler
import ledger_pipeline
import llm_client
import party_resolver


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
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    assert path.is_file(), "missing component " + slug + " at " + str(path)
    return load_module(str(path), module_name)


def test_cs_fact_003_build_merges_organizations_across_tables(tmp_path, monkeypatch):
    # The real dmt command, beside the running interpreter, links not resolved.
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt command is missing: " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    gen = gen_dir()
    repo_root = str(gen.parent)

    fp_config = load_dependency("fp-config")
    build_task = load_dependency("build-task")

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)

    text = fp_config.default_config_text()
    pattern = re.compile(r'^(\s*provider\s*=\s*)"[^"\n]*"', re.MULTILINE)
    assert pattern.search(text), "default config has no provider line"
    text = pattern.sub(lambda m: m.group(1) + '"none"', text)
    (workspace / "factpull.toml").write_text(text, encoding="utf-8")

    (sources / "customers.csv").write_text(
        "customer_id,company\n1,ACME Corporation\n", encoding="utf-8"
    )
    (sources / "accounts.csv").write_text(
        "account_id,company_name\nA1,Acme Corp\n", encoding="utf-8"
    )
    assert sorted(os.listdir(str(sources))) == ["accounts.csv", "customers.csv"]

    monkeypatch.chdir(str(workspace))
    try:
        rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    except SystemExit as exc:
        rc = exc.code
    assert (rc if rc is not None else 0) == 0

    config = fp_config.load_config(str(workspace))
    db_path = str(field(field(config, "output"), "duckdb_path"))
    if not os.path.isabs(db_path):
        db_path = os.path.join(str(workspace), db_path)
    assert os.path.isfile(db_path), "no database at " + db_path

    import duckdb

    con = duckdb.connect(db_path, read_only=True)
    try:
        orgs = con.execute(
            "SELECT party_id, name, members FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        assert len(orgs) == 1, orgs
        party_id, name, members = orgs[0]
        assert name in ("ACME Corporation", "Acme Corp")
        assert int(members) == 2

        rows = con.execute(
            "SELECT member_kind, member_ref, source_id, name FROM main.party_member WHERE party_id = ?",
            [party_id],
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2, rows
    assert all(r[0] == "table_row" for r in rows), rows
    assert sorted(r[2] for r in rows) == ["sources/accounts.csv", "sources/customers.csv"]
    assert sorted(r[3] for r in rows) == ["ACME Corporation", "Acme Corp"]