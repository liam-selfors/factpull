# hotdocs-criterion: sha256:2c5a2e0ec20872c4c78a7896abedefd458045dd4f93730718f897c9be33ff78d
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


def gen_dir():
    return next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    assert path.is_file(), "no module for " + slug + " at " + str(path)
    return load_module(str(path), module_name)


def set_provider_none(text):
    pattern = re.compile(r"^(\s*provider\s*=\s*).*$", re.MULTILINE)
    if pattern.search(text):
        return pattern.sub(lambda m: m.group(1) + '"none"', text)
    section = re.compile(r"^\[model\]\s*$", re.MULTILINE)
    m = section.search(text)
    if m:
        return text[: m.end()] + '\nprovider = "none"' + text[m.end():]
    if not text.endswith("\n"):
        text += "\n"
    return text + '\n[model]\nprovider = "none"\n'


def has_provider_none(obj):
    if isinstance(obj, dict):
        if obj.get("provider") == "none":
            return True
        return any(has_provider_none(v) for v in obj.values())
    return False


def test_cs_fact_003_build_merges_two_spellings_of_one_organization(tmp_path, monkeypatch):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt command is missing at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    repo_root = str(gen_dir().parent)
    fp_config = load_dependency("fp-config")
    build_task = load_dependency("build-task")

    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    config_text = set_provider_none(fp_config.default_config_text())
    (workspace / "factpull.toml").write_text(config_text, encoding="utf-8")
    try:
        import tomllib
    except ImportError:  # pragma: no cover
        tomllib = None
    if tomllib is not None:
        assert has_provider_none(tomllib.loads(config_text)), config_text

    (workspace / "sources" / "customers.csv").write_text(
        "customer_id,company\n1,ACME Corporation\n", encoding="utf-8")
    (workspace / "sources" / "accounts.csv").write_text(
        "account_id,company_name\n1,Acme Corp\n", encoding="utf-8")

    monkeypatch.chdir(workspace)
    out, err = io.StringIO(), io.StringIO()
    try:
        with redirect_stdout(out), redirect_stderr(err):
            rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    except SystemExit as exc:
        rc = exc.code
    rc = 0 if rc is None else int(rc)
    assert rc == 0, "build exited " + str(rc) + "\nstdout:\n" + out.getvalue() + "\nstderr:\n" + err.getvalue()

    config = fp_config.load_config(str(workspace))
    db_path = field(field(config, "output"), "duckdb_path")
    db_path = str(db_path)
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
        assert name in ("ACME Corporation", "Acme Corp"), name
        assert int(members) == 2, members

        rows = con.execute(
            "SELECT member_kind, member_ref, source_id FROM main.party_member WHERE party_id = ?",
            [party_id],
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2, rows
    assert all(r[0] == "table_row" for r in rows), rows
    assert sorted(r[2] for r in rows) == ["sources/accounts.csv", "sources/customers.csv"], rows