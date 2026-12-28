# hotdocs-criterion: sha256:13dc1ccbcbf52356d502dc625e6c8e8fc66baf4a768bc47883f57499d5aae8d4
"""CS-FACT-003: two table rows naming one organization become one party.

Given a workspace whose model provider is "none" and whose sources folder
holds only customers.csv ("company" = "ACME Corporation") and accounts.csv
("company_name" = "Acme Corp"), with the real readers, pipelines and party
resolver and the real dmt command named by FACTPULL_DMT, "factpull build"
exits 0, the "party" table holds exactly one "organization" row for the two
names with 2 members, and "party_member" links that party to one table row
of each source.
"""

import importlib.util
import io
import os
import re
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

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
    assert path.is_file(), "no module for " + slug + " at " + str(base)
    return load_module(str(path), module_name)


def real_dmt():
    # The folder of the running interpreter, links not resolved.
    return os.path.join(os.path.dirname(sys.executable), "dmt")


def write_workspace(workspace, fp_config):
    text = fp_config.default_config_text()
    new_text, n = re.subn(r'(?m)^(\s*provider\s*=\s*)"[^"\n]*"', r'\1"none"', text)
    assert n >= 1, "default config text has no model provider line to set:\n" + text
    (workspace / "factpull.toml").write_text(new_text, encoding="utf-8")
    sources = workspace / "sources"
    sources.mkdir()
    (sources / "customers.csv").write_text(
        "customer_id,company\n1,ACME Corporation\n", encoding="utf-8"
    )
    (sources / "accounts.csv").write_text(
        "account_id,company_name\n10,Acme Corp\n", encoding="utf-8"
    )


def run_build(build_task, workspace, repo_root):
    out = io.StringIO()
    err = io.StringIO()
    try:
        with redirect_stdout(out), redirect_stderr(err):
            rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    except SystemExit as exc:
        rc = exc.code
    if rc is None:
        rc = 0
    return rc, out.getvalue(), err.getvalue()


def test_cs_fact_003_two_names_one_organization_party(tmp_path, monkeypatch):
    dmt = real_dmt()
    # The real dmt must exist: the test fails (never skips) and writes no fake.
    assert os.path.isfile(dmt), "the real dmt command is missing at " + dmt
    assert os.access(dmt, os.X_OK), "the real dmt command is not executable: " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    repo_root = str(gen_dir().parent)
    fp_config = load_dependency("fp-config")
    build_task = load_dependency("build-task")

    workspace = tmp_path / "ws"
    workspace.mkdir()
    write_workspace(workspace, fp_config)
    listing = sorted(p.name for p in (workspace / "sources").iterdir())
    assert listing == ["accounts.csv", "customers.csv"]

    monkeypatch.chdir(workspace)
    rc, out, err = run_build(build_task, workspace, repo_root)
    assert rc == 0, "factpull build exited " + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err

    config = fp_config.load_config(str(workspace))
    db_path = str(field(field(config, "output"), "duckdb_path"))
    if not os.path.isabs(db_path):
        db_path = os.path.join(str(workspace), db_path)
    assert os.path.isfile(db_path), "no database at " + db_path + "\nstdout:\n" + out

    import duckdb

    con = duckdb.connect(db_path, read_only=True)
    try:
        orgs = con.execute(
            "SELECT party_id, name, members FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        assert len(orgs) == 1, "expected exactly one organization party, got " + repr(orgs)
        party_id, _name, members = orgs[0]
        assert int(members) == 2, "organization party has members " + repr(members)

        rows = con.execute(
            "SELECT member_kind, member_ref, source_id, name FROM main.party_member WHERE party_id = ?",
            [party_id],
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2, "party_member rows for the party: " + repr(rows)
    for member_kind, member_ref, _source_id, _n in rows:
        assert member_kind == "table_row", repr(rows)
        assert member_ref is not None and member_ref != "", repr(rows)
    assert sorted(r[2] for r in rows) == ["sources/accounts.csv", "sources/customers.csv"], repr(rows)
    assert sorted(r[3] for r in rows) == ["ACME Corporation", "Acme Corp"], repr(rows)