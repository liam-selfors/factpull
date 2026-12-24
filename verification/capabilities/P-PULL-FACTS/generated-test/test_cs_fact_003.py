# hotdocs-criterion: sha256:347378297ec71d9cfb5184f9f1942592875ea2cb6254d06167f97abccb2d5be1
"""CS-FACT-003: two tables naming one company give one organization party.

A real `factpull build` (no reader, pipeline or party component faked) over a
workspace whose model provider is "none" and whose sources are two CSV files,
one naming "ACME Corporation" in a "company" column and one naming
"Acme Corp" in a "company_name" column, exits 0 and loads one "organization"
party with 2 members, linked in "party_member" to one table row of each file.
"""

import importlib.util
import os
import re
import sys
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


def _gen_dir():
    return next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")


def _load_tool_module(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    assert path.is_file(), "no module file for " + slug + " under " + str(gen)
    return load_module(str(path), module_name)


def _config_text_with_provider_none(default_text):
    pattern = re.compile(r'^(\s*provider\s*=\s*)"[^"\n]*"', re.MULTILINE)
    if pattern.search(default_text):
        return pattern.sub(lambda m: m.group(1) + '"none"', default_text, count=1)
    section = re.compile(r"^\[model\]\s*$", re.MULTILINE)
    match = section.search(default_text)
    if match:
        end = match.end()
        return default_text[:end] + '\nprovider = "none"' + default_text[end:]
    text = default_text
    if text and not text.endswith("\n"):
        text = text + "\n"
    return text + '\n[model]\nprovider = "none"\n'


def test_cs_fact_003_two_tables_one_organization_party(tmp_path, monkeypatch):
    # The real dmt command, beside the running interpreter (links not resolved).
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "the real dmt command is missing: " + dmt

    fp_config = _load_tool_module("fp-config")
    build_task = _load_tool_module("build-task")
    tool_root = str(_gen_dir().parent)

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)

    config_text = _config_text_with_provider_none(fp_config.default_config_text())
    (workspace / "factpull.toml").write_text(config_text, encoding="utf-8")

    (sources / "customers.csv").write_text(
        "customer_id,company\n" + "1,ACME Corporation\n", encoding="utf-8"
    )
    (sources / "accounts.csv").write_text(
        "account_id,company_name\n" + "10,Acme Corp\n", encoding="utf-8"
    )

    config = fp_config.load_config(str(workspace))
    model_section = None
    try:
        model_section = field(config, "model")
    except (KeyError, AttributeError):
        model_section = None
    if model_section is not None:
        try:
            provider = field(model_section, "provider")
        except (KeyError, AttributeError):
            provider = None
        if provider is not None:
            assert provider == "none"

    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.chdir(str(workspace))

    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=tool_root)
    code = 0 if code is None else int(code)
    assert code == 0, "factpull build exited " + repr(code)

    output = field(config, "output")
    db_path = field(output, "duckdb_path")
    if not os.path.isabs(str(db_path)):
        db_path = os.path.join(str(workspace), str(db_path))
    assert os.path.isfile(db_path), "no database at " + repr(db_path)

    import duckdb

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        orgs = con.execute(
            "SELECT party_id, name, members FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        members = con.execute(
            "SELECT member_kind, member_ref, party_id, source_id, name FROM main.party_member"
        ).fetchall()
    finally:
        con.close()

    assert len(orgs) == 1, "expected exactly one organization party, got " + repr(orgs)
    party_id, party_name, member_count = orgs[0]
    assert int(member_count) == 2, "expected 2 members, got " + repr(member_count)
    assert party_name in ("ACME Corporation", "Acme Corp"), repr(party_name)

    linked = [m for m in members if m[2] == party_id]
    assert len(linked) == 2, "expected 2 party_member rows, got " + repr(linked)
    for member_kind, member_ref, _pid, _sid, _name in linked:
        assert member_kind == "table_row", repr(member_kind)
        assert ":" in str(member_ref), repr(member_ref)

    by_source = {}
    for row in linked:
        by_source.setdefault(row[3], []).append(row)
    assert sorted(by_source) == ["sources/accounts.csv", "sources/customers.csv"], repr(by_source)
    assert len(by_source["sources/customers.csv"]) == 1
    assert len(by_source["sources/accounts.csv"]) == 1
    names = sorted(row[4] for row in linked)
    assert names == ["ACME Corporation", "Acme Corp"], repr(names)