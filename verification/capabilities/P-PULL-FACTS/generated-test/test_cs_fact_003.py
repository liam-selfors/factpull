# hotdocs-criterion: sha256:1e7e8182480c96beb6303a6374c3c1b0446729f9587bf5a88447aca90a5750d8
import importlib.util
import os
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


def load_gen(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if not path.is_file():
        return None
    if module_name in sys.modules:
        existing = sys.modules[module_name]
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def set_provider_none(text):
    lines = text.splitlines()
    out = []
    section = None
    seen_model = False
    replaced = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if section == "model" and not replaced:
                out.append('provider = "none"')
                replaced = True
            section = stripped[1:-1].strip()
            if section == "model":
                seen_model = True
            out.append(line)
            continue
        if section == "model" and not replaced:
            key = stripped.split("=", 1)[0].strip()
            if "=" in stripped and key == "provider" and not stripped.startswith("#"):
                out.append('provider = "none"')
                replaced = True
                continue
        out.append(line)
    if section == "model" and not replaced:
        out.append('provider = "none"')
        replaced = True
    if not seen_model:
        out.append("")
        out.append("[model]")
        out.append('provider = "none"')
    return "\n".join(out) + "\n"


def config_text():
    try:
        fp_config = load_gen("fp-config")
        if fp_config is not None and hasattr(fp_config, "default_config_text"):
            return set_provider_none(fp_config.default_config_text())
    except Exception:
        pass
    return "[model]\n" + "provider = " + '"none"' + "\n"


def duckdb_path(ws):
    try:
        fp_config = load_gen("fp-config")
        if fp_config is not None:
            p = fp_config.load_config(ws).output.duckdb_path
            if p:
                p = str(p)
                if not os.path.isabs(p):
                    p = os.path.join(ws, p)
                if os.path.isfile(p):
                    return p
    except Exception:
        pass
    found = sorted(Path(ws).rglob("*.duckdb"))
    assert found, "no duckdb database written in " + repr(ws)
    return str(found[0])


def test_cs_fact_003_two_spellings_of_one_company_become_one_party(tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt command not found at " + repr(dmt))
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text(
        "customer_id,company\n" + "1,ACME Corporation\n", encoding="utf-8"
    )
    (sources / "accounts.csv").write_text(
        "account_id,company_name\n" + "10,Acme Corp\n", encoding="utf-8"
    )
    (ws / "factpull.toml").write_text(config_text(), encoding="utf-8")

    build_task = load_gen("build-task")
    assert build_task is not None, "gen/build-task not found"
    repo_root = str(gen_dir().parent)

    monkeypatch.chdir(ws)
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    captured = capsys.readouterr()
    assert int(rc or 0) == 0, (
        "factpull build exited " + repr(rc) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )

    import duckdb

    db = duckdb_path(str(ws))
    con = duckdb.connect(db, read_only=True)
    try:
        orgs = con.execute(
            "SELECT party_id, name, members FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        assert len(orgs) == 1, "expected one organization party, got " + repr(orgs)
        party_id, name, members = orgs[0]
        assert int(members) == 2
        assert name in ("ACME Corporation", "Acme Corp")

        rows = con.execute(
            "SELECT member_kind, member_ref, source_id, name FROM main.party_member WHERE party_id = ?",
            [party_id],
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2, repr(rows)
    by_source = {}
    for member_kind, member_ref, source_id, mname in rows:
        assert member_kind == "table_row", repr(rows)
        by_source.setdefault(source_id, []).append((member_ref, mname))
    assert sorted(by_source) == ["sources/accounts.csv", "sources/customers.csv"], repr(rows)
    assert len(by_source["sources/customers.csv"]) == 1
    assert len(by_source["sources/accounts.csv"]) == 1
    assert by_source["sources/customers.csv"][0][1] == "ACME Corporation"
    assert by_source["sources/accounts.csv"][0][1] == "Acme Corp"