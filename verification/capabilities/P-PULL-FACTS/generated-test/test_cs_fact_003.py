# hotdocs-criterion: sha256:3cf16ebe12c5563b188e3e7b2add3458f3e6dc1a85272f574bc2b4907c0cf047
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


def load_dep(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    assert path.is_file(), "no module file for " + slug + " under " + str(base)
    return load_module(str(path), module_name)


def config_with_provider_none(text):
    pattern = re.compile(r"^(\s*provider\s*=\s*).*$", re.M)
    if pattern.search(text):
        return pattern.sub(lambda m: m.group(1) + '"none"', text, count=1)
    section = re.compile(r"^\s*\[model\]\s*$", re.M)
    m = section.search(text)
    if m:
        return text[: m.end()] + '\nprovider = "none"' + text[m.end():]
    return text.rstrip("\n") + '\n\n[model]\nprovider = "none"\n'


def test_cs_fact_003_two_spellings_of_one_company_make_one_party(tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.exists(dmt):
        pytest.fail("the real dmt command is missing: " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    fp_config = load_dep("fp-config")
    build_task = load_dep("build-task")
    repo_root = str(gen_dir().parent)

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    text = config_with_provider_none(fp_config.default_config_text())
    (ws / "factpull.toml").write_text(text, encoding="utf-8")
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,company\n1,ACME Corporation\n", encoding="utf-8")
    (ws / "sources" / "accounts.csv").write_text(
        "account_id,company_name\n10,Acme Corp\n", encoding="utf-8")

    config = fp_config.load_config(str(ws))
    model_cfg = getattr(config, "model", None)
    if model_cfg is not None and hasattr(model_cfg, "provider"):
        assert model_cfg.provider == "none"

    monkeypatch.chdir(ws)
    result = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    out = capsys.readouterr()
    code = 0 if result is None else int(result)
    assert code == 0, "build failed: " + out.out + "\n" + out.err

    db_path = fp_config.load_config(str(ws)).output.duckdb_path
    if not os.path.isabs(db_path):
        db_path = os.path.join(str(ws), db_path)
    assert os.path.isfile(db_path), "no database at " + db_path

    import duckdb

    con = duckdb.connect(db_path, read_only=True)
    try:
        orgs = con.execute(
            "SELECT party_id, name, members FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        assert len(orgs) == 1, orgs
        party_id, name, members = orgs[0]
        assert int(members) == 2
        member_rows = con.execute(
            "SELECT member_kind, member_ref, source_id, name FROM main.party_member WHERE party_id = ?",
            [party_id],
        ).fetchall()
    finally:
        con.close()

    assert len(member_rows) == 2, member_rows
    assert all(r[0] == "table_row" for r in member_rows), member_rows
    assert sorted(r[2] for r in member_rows) == ["sources/accounts.csv", "sources/customers.csv"]
    assert sorted(r[3] for r in member_rows) == ["ACME Corporation", "Acme Corp"]