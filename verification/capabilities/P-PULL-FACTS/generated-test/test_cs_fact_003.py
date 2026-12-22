# hotdocs-criterion: sha256:7d2f018b44067e3e93f71839ec7a5039b6a45841cca53f74e15f0ba334d7982e
import importlib.util
import os
import re
import sys
from pathlib import Path

import claim_matcher


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(claim_matcher.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    assert path.is_file(), "missing real component " + slug + " at " + str(path)
    return load_module(str(path), module_name)


def _config_with_provider_none(text):
    lines = text.splitlines()
    replaced = False
    out = []
    for line in lines:
        if re.match(r"^\s*provider\s*=", line):
            out.append('provider = "none"')
            replaced = True
        else:
            out.append(line)
    if not replaced:
        inserted = False
        result = []
        for line in out:
            result.append(line)
            if not inserted and line.strip() == "[model]":
                result.append('provider = "none"')
                inserted = True
        out = result
        if not inserted:
            out.append("")
            out.append("[model]")
            out.append('provider = "none"')
    return "\n".join(out) + "\n"


def _rows(con, table):
    cur = con.execute("SELECT * FROM main." + table)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def test_cs_fact_003_build_merges_org_names_across_tables(tmp_path, monkeypatch):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "real dmt command missing at " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    fp_config = _load_dep("fp-config")
    build_task = _load_dep("build-task")

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    config_text = _config_with_provider_none(fp_config.default_config_text())
    (workspace / "factpull.toml").write_text(config_text, encoding="utf-8")
    (sources / "customers.csv").write_text(
        "customer_id,company\n1,ACME Corporation\n", encoding="utf-8")
    (sources / "accounts.csv").write_text(
        "account_id,company_name\n10,Acme Corp\n", encoding="utf-8")

    monkeypatch.chdir(workspace)
    repo_root = str(_gen_dir().parent)
    try:
        rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    except SystemExit as exc:
        rc = exc.code
    rc = 0 if rc is None else rc
    assert rc == 0, "factpull build exited " + repr(rc)

    cfg = fp_config.load_config(str(workspace))
    db_path = str(field(field(cfg, "output"), "duckdb_path"))
    if not os.path.isabs(db_path):
        db_path = os.path.join(str(workspace), db_path)
    assert os.path.isfile(db_path), "no database at " + db_path

    import duckdb

    con = duckdb.connect(db_path, read_only=True)
    try:
        parties = _rows(con, "party")
        members = _rows(con, "party_member")
    finally:
        con.close()

    orgs = [p for p in parties if p["kind"] == "organization"]
    assert len(orgs) == 1, orgs
    org = orgs[0]
    assert int(org["members"]) == 2
    assert org["name"] in ("ACME Corporation", "Acme Corp")

    linked = [m for m in members if m["party_id"] == org["party_id"]]
    assert len(linked) == 2, linked
    assert all(m["member_kind"] == "table_row" for m in linked), linked
    by_source = sorted(m["source_id"] for m in linked)
    assert by_source == ["sources/accounts.csv", "sources/customers.csv"], linked
    names = sorted(m["name"] for m in linked)
    assert names == ["ACME Corporation", "Acme Corp"], linked