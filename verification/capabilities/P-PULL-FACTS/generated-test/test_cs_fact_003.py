# hotdocs-criterion: sha256:adc0dd495356ca022b09fe3f26430ca066b20789c31feeadedf640f7beca438c
import importlib.util
import io
import os
import re
import sys
from contextlib import redirect_stderr, redirect_stdout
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


def _gen_dir():
    return next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    assert path.is_file(), "missing tool copy of " + slug + " at " + str(path)
    return load_module(str(path), module_name)


def _config_text(fp_config):
    text = fp_config.default_config_text()
    new, n = re.subn(r'(?m)^(\s*provider\s*=\s*)"[^"\n]*"', r'\1"none"', text)
    if n == 0:
        new, n = re.subn(r"(?m)^(\s*provider\s*=\s*)'[^'\n]*'", r'\1"none"', text)
    if n == 0:
        if re.search(r"(?m)^\s*\[model\]\s*$", text):
            new = re.sub(r"(?m)^(\s*\[model\]\s*)$", r'\1\nprovider = "none"', text, count=1)
        else:
            new = text.rstrip("\n") + '\n\n[model]\nprovider = "none"\n'
    return new


def test_cs_fact_003_build_merges_org_names_into_one_party(tmp_path, monkeypatch):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt command not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    gen = _gen_dir()
    repo_root = str(gen.parent)

    fp_config = _load_dep("fp-config")
    build_task = _load_dep("build-task")

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "factpull.toml").write_text(_config_text(fp_config), encoding="utf-8")
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,company\n1,ACME Corporation\n", encoding="utf-8"
    )
    (ws / "sources" / "accounts.csv").write_text(
        "account_id,company_name\n100,Acme Corp\n", encoding="utf-8"
    )

    config = fp_config.load_config(str(ws))
    try:
        model_cfg = field(config, "model")
        provider = field(model_cfg, "provider")
        assert provider == "none", "config model provider is " + repr(provider)
    except (KeyError, AttributeError):
        pass

    monkeypatch.chdir(str(ws))
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    rc = 0 if rc is None else int(rc)
    assert rc == 0, "build exited " + str(rc) + "\nstdout:\n" + out.getvalue() + "\nstderr:\n" + err.getvalue()

    config = fp_config.load_config(str(ws))
    db_path = str(field(field(config, "output"), "duckdb_path"))
    if not os.path.isabs(db_path):
        db_path = os.path.join(str(ws), db_path)
    assert os.path.isfile(db_path), "no database at " + db_path

    import duckdb

    con = duckdb.connect(db_path, read_only=True)
    try:
        orgs = con.execute(
            "SELECT party_id, name, members FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        assert len(orgs) == 1, "organization parties: " + repr(orgs)
        party_id, _name, members = orgs[0]
        assert int(members) == 2

        rows = con.execute(
            "SELECT member_kind, member_ref, source_id FROM main.party_member WHERE party_id = ?",
            [party_id],
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2, "members: " + repr(rows)
    for member_kind, member_ref, _source in rows:
        assert member_kind == "table_row", repr(rows)
        assert re.fullmatch(r"[^:]+:\d+(:.*)?", member_ref), repr(rows)
    assert sorted(r[2] for r in rows) == ["sources/accounts.csv", "sources/customers.csv"]