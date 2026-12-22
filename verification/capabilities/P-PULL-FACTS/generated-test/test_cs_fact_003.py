# hotdocs-criterion: sha256:34e4606a92d53b4ab6dadadde89be5b7b41c9c37e81b6e6f29a73d9d5b52d022
"""CS-FACT-003: a real build with no model merges two spellings of one
company, read from two tables, into one organization party."""

import importlib.util
import os
import re
import sys
from pathlib import Path

import claim_matcher  # noqa: F401  (locates the gen directory)
import conversation_pipeline  # noqa: F401
import ledger_pipeline  # noqa: F401
import party_resolver  # noqa: F401


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def gen_dir():
    return next(p for p in Path(claim_matcher.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    assert path.is_file(), "no module file for " + slug + " under " + str(base)
    return load_module(str(path), module_name)


def config_with_provider_none(text):
    lines = text.splitlines()
    section = ""
    replaced = False
    provider_re = re.compile(r"^\s*provider\s*=")
    for i, line in enumerate(lines):
        header = re.match(r"^\s*\[([^\]]+)\]\s*$", line)
        if header:
            section = header.group(1).strip().lower()
            continue
        if provider_re.match(line) and ("model" in section or "llm" in section):
            lines[i] = 'provider = "none"'
            replaced = True
    if not replaced:
        for i, line in enumerate(lines):
            if provider_re.match(line):
                lines[i] = 'provider = "none"'
                replaced = True
                break
    if not replaced:
        for i, line in enumerate(lines):
            if re.match(r"^\s*\[model\]\s*$", line):
                lines.insert(i + 1, 'provider = "none"')
                replaced = True
                break
    out = "\n".join(lines) + "\n"
    if not replaced:
        out = out + "\n[model]\n" + 'provider = "none"' + "\n"
    return out


def test_cs_fact_003_one_organization_party_from_two_tables(tmp_path, monkeypatch, capsys):
    # The real dmt command, next to the running interpreter (links not resolved).
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "real dmt command missing at " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    fp_config = load_dependency("fp-config")
    build_task = load_dependency("build-task")
    repo_root = str(gen_dir().parent)

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (workspace / "factpull.toml").write_text(
        config_with_provider_none(fp_config.default_config_text()), encoding="utf-8"
    )
    (sources / "customers.csv").write_text(
        "customer_id,company\n" + "1,ACME Corporation\n", encoding="utf-8"
    )
    (sources / "accounts.csv").write_text(
        "account_id,company_name\n" + "1,Acme Corp\n", encoding="utf-8"
    )
    (sources / "note.vtt").write_text(
        "WEBVTT\n\n"
        + "00:00:00.000 --> 00:00:04.000\n"
        + "<v Dana Reyes>The shipment leaves the warehouse on Tuesday.\n",
        encoding="utf-8",
    )

    config = fp_config.load_config(str(workspace))
    try:
        provider = field(field(config, "model"), "provider")
    except (KeyError, AttributeError, TypeError):
        provider = "none"
    assert provider in ("none", None), "config model provider is " + repr(provider)

    monkeypatch.chdir(workspace)
    rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    captured = capsys.readouterr()
    rc = 0 if rc is None else rc
    assert rc == 0, "build exited " + repr(rc) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    db_path = field(field(fp_config.load_config(str(workspace)), "output"), "duckdb_path")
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
        assert len(orgs) == 1, "organization parties: " + repr(orgs)
        party_id, name, members = orgs[0]
        assert int(members) == 2
        assert name in ("ACME Corporation", "Acme Corp")

        rows = con.execute(
            "SELECT member_kind, member_ref, source_id, name FROM main.party_member "
            "WHERE party_id = ? ORDER BY source_id",
            [party_id],
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2, "members: " + repr(rows)
    assert all(r[0] == "table_row" for r in rows), repr(rows)
    assert sorted(r[2] for r in rows) == ["sources/accounts.csv", "sources/customers.csv"]
    assert sorted(r[3] for r in rows) == ["ACME Corporation", "Acme Corp"]
    for r in rows:
        assert re.fullmatch(r"[^:]+:\d+:org", r[1]), "member_ref " + repr(r[1])