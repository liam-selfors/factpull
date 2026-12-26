# hotdocs-criterion: sha256:df3113d100bb4ccd37114c5cff57d89a90ec7a0ce4e490f64966555c147f7065
"""CS-FACT-003: two tables naming one company give one organization party.

Runs the real "factpull build" (build-task main, loaded from the tool's
own gen directory, no component faked) over a workspace whose config sets
the model provider to "none", with the real dmt command next to the
running Python interpreter named by FACTPULL_DMT.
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


def load_tool_module(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    assert path.is_file(), "no tool copy of " + slug + " at " + str(base)
    return load_module(str(path), module_name)


def config_with_provider_none(text):
    pattern = re.compile(r'(?m)^(\s*provider\s*=\s*)("[^"\n]*"|\'[^\'\n]*\'|[^\s#\n]+)')
    if pattern.search(text):
        return pattern.sub(lambda m: m.group(1) + '"none"', text, count=1)
    header = re.compile(r"(?m)^\[model\]\s*$")
    m = header.search(text)
    if m:
        return text[: m.end()] + '\nprovider = "none"' + text[m.end():]
    if not text.endswith("\n"):
        text += "\n"
    return text + '\n[model]\nprovider = "none"\n'


def test_cs_fact_003_two_tables_one_organization_party(tmp_path, monkeypatch):
    # The real dmt command, links not resolved; missing means failure.
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt command is missing: " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    tool_root = str(gen_dir().parent)
    fp_config = load_tool_module("fp-config")
    build_task = load_tool_module("build-task")

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    text = fp_config.default_config_text()
    (workspace / "factpull.toml").write_text(config_with_provider_none(text), encoding="utf-8")
    (sources / "customers.csv").write_text(
        "customer_id,company\n" + "1,ACME Corporation\n", encoding="utf-8"
    )
    (sources / "accounts.csv").write_text(
        "account_id,company_name\n" + "1,Acme Corp\n", encoding="utf-8"
    )
    assert sorted(os.listdir(sources)) == ["accounts.csv", "customers.csv"]

    config = fp_config.load_config(str(workspace))
    try:
        model_section = field(config, "model")
        provider = field(model_section, "provider")
    except (KeyError, AttributeError):
        provider = None
    if provider is not None:
        assert provider == "none"

    monkeypatch.chdir(workspace)
    try:
        rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=tool_root)
    except SystemExit as exc:
        rc = exc.code
    rc = 0 if rc is None else int(rc)
    assert rc == 0, "factpull build exited " + repr(rc)

    output = field(config, "output")
    db_path = field(output, "duckdb_path")
    db_path = str(db_path)
    if not os.path.isabs(db_path):
        db_path = os.path.join(str(workspace), db_path)
    assert os.path.isfile(db_path), "no database at " + db_path

    import duckdb

    con = duckdb.connect(db_path, read_only=True)
    try:
        orgs = con.execute(
            "SELECT party_id, name, CAST(members AS BIGINT) FROM main.party WHERE kind = 'organization'"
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

    assert len(rows) == 2, "members of the organization: " + repr(rows)
    assert all(r[0] == "table_row" for r in rows), repr(rows)
    by_source = sorted(r[2] for r in rows)
    assert by_source == ["sources/accounts.csv", "sources/customers.csv"], repr(rows)