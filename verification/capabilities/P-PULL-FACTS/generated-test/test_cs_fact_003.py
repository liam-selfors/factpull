# hotdocs-criterion: sha256:730c54665a5e840bc3720e0972e7b88dad5f3eb5d2a9294a38781ef73d1bd9f7
"""CS-FACT-003: two tables naming one company in different spellings build
one organization party with two table-row members, end to end, with the
real readers, pipelines, party resolver and the real dmt command."""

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


def _load_dep(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    assert path.is_file(), "missing component " + repr(slug) + " at " + repr(str(path))
    return load_module(str(path), module_name)


def _config_with_provider_none(text):
    pattern = re.compile(r'^(\s*)provider\s*=.*$', re.MULTILINE)
    if pattern.search(text):
        return pattern.sub(lambda m: m.group(1) + 'provider = "none"', text, count=1)
    header = re.compile(r'^\[model\]\s*$', re.MULTILINE)
    m = header.search(text)
    if m:
        return text[: m.end()] + '\nprovider = "none"' + text[m.end():]
    if not text.endswith("\n"):
        text = text + "\n"
    return text + '\n[model]\nprovider = "none"\n'


def test_cs_fact_003_two_tables_one_organization_party(tmp_path, monkeypatch):
    # The real dmt command, beside the running interpreter, links not resolved.
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "the real dmt command is missing at " + repr(dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    gen = _gen_dir()
    tool_root = str(gen.parent)
    fp_config = _load_dep("fp-config")
    build_task = _load_dep("build-task")

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)

    config_text = _config_with_provider_none(fp_config.default_config_text())
    (ws / "factpull.toml").write_text(config_text, encoding="utf-8")

    (sources / "customers.csv").write_text(
        "customer_id,company\n" + "1,ACME Corporation\n", encoding="utf-8"
    )
    (sources / "accounts.csv").write_text(
        "account_id,company_name\n" + "1,Acme Corp\n", encoding="utf-8"
    )

    config = fp_config.load_config(str(ws))
    model_section = field(config, "model")
    assert field(model_section, "provider") == "none"

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=tool_root)
    code = 0 if code is None else int(code)
    assert code == 0

    db_path = field(field(fp_config.load_config(str(ws)), "output"), "duckdb_path")
    if not os.path.isabs(db_path):
        db_path = os.path.join(str(ws), db_path)
    assert os.path.isfile(db_path), "no database at " + repr(db_path)

    import duckdb

    con = duckdb.connect(db_path, read_only=True)
    try:
        orgs = con.execute(
            "SELECT party_id, name, members FROM main.party WHERE kind = 'organization'"
        ).fetchall()
        assert len(orgs) == 1, "organization parties: " + repr(orgs)
        party_id, name, members = orgs[0]
        assert int(members) == 2
        assert name in ("ACME Corporation", "Acme Corp")

        rows = con.execute(
            "SELECT member_kind, member_ref, source_id FROM main.party_member "
            "WHERE party_id = ? ORDER BY source_id",
            [party_id],
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2, "members: " + repr(rows)
    assert all(r[0] == "table_row" for r in rows), repr(rows)
    assert sorted(r[2] for r in rows) == ["sources/accounts.csv", "sources/customers.csv"]