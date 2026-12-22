# hotdocs-criterion: sha256:198ba3eb322aca8b161d633ebaf3e73065684df720f529adfbb89b89c1d7c97c
import contextlib
import importlib.util
import io
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import claim_matcher
import conversation_pipeline
import ledger_pipeline
import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def gen_dir():
    return next(p for p in Path(claim_matcher.__file__).resolve().parents if p.name == "gen")


def find_gen_module(slug):
    base = gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg, module_name
    return None, module_name


def set_provider_none(text):
    lines = text.splitlines()
    section = None
    candidates = []
    model_header_index = None
    for i, line in enumerate(lines):
        m = re.match(r"^\s*\[([^\]]+)\]\s*$", line)
        if m:
            section = m.group(1).strip()
            if section in ("model", "llm") and model_header_index is None:
                model_header_index = i
            continue
        if re.match(r"^\s*#?\s*provider\s*=", line):
            candidates.append((i, section))
    chosen = None
    for i, sec in candidates:
        if sec is not None and ("model" in sec or "llm" in sec):
            chosen = i
            break
    if chosen is None and candidates:
        chosen = candidates[0][0]
    if chosen is not None:
        lines[chosen] = 'provider = "none"'
    elif model_header_index is not None:
        lines.insert(model_header_index + 1, 'provider = "none"')
    else:
        lines.append("")
        lines.append("[model]")
        lines.append('provider = "none"')
    return "\n".join(lines) + "\n"


def test_cs_fact_003_tables_naming_one_company_give_one_party(tmp_path, monkeypatch):
    bin_dir = os.path.dirname(sys.executable)
    dmt = os.path.join(bin_dir, "dmt")
    assert os.path.isfile(dmt), "the real dmt command is missing at " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    fp_config_path, fp_config_name = find_gen_module("fp-config")
    assert fp_config_path is not None, "fp-config module not found under gen"
    fp_config = load_module(str(fp_config_path), fp_config_name)

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    config_text = set_provider_none(fp_config.default_config_text())
    (ws / "factpull.toml").write_text(config_text, encoding="utf-8")

    (ws / "sources" / "customers.csv").write_text(
        "customer_id,company\n1,ACME Corporation\n", encoding="utf-8"
    )
    (ws / "sources" / "accounts.csv").write_text(
        "account_id,company_name\n10,Acme Corp\n", encoding="utf-8"
    )
    (ws / "sources" / "note.vtt").write_text(
        "WEBVTT\n\n00:00:00.000 --> 00:00:04.000\n<v Dana>We will meet again next week.\n",
        encoding="utf-8",
    )

    cfg = fp_config.load_config(str(ws))
    try:
        model_section = field(cfg, "model")
        provider = field(model_section, "provider")
    except (AttributeError, KeyError, TypeError):
        provider = None
    if provider is not None:
        assert provider == "none"

    monkeypatch.chdir(ws)
    repo_root = str(gen_dir().parent)

    build_path, build_name = find_gen_module("build-task")
    out = io.StringIO()
    err = io.StringIO()
    if build_path is not None:
        build_task = load_module(str(build_path), build_name)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
        rc = 0 if rc is None else int(rc)
        log = out.getvalue() + err.getvalue()
    else:
        factpull = os.path.join(bin_dir, "factpull")
        assert os.path.isfile(factpull), "no build-task module and no factpull command"
        proc = subprocess.run(
            [factpull, "build", "--workspace", str(ws)],
            cwd=str(ws),
            capture_output=True,
            text=True,
            env=dict(os.environ),
        )
        rc = proc.returncode
        log = proc.stdout + proc.stderr

    assert rc == 0, "factpull build failed: " + log

    db_path = field(field(fp_config.load_config(str(ws)), "output"), "duckdb_path")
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
        assert name in ("ACME Corporation", "Acme Corp")

        rows = con.execute(
            "SELECT member_kind, member_ref, source_id, name FROM main.party_member WHERE party_id = ?",
            [party_id],
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 2, rows
    assert all(r[0] == "table_row" for r in rows), rows
    by_source = sorted(r[2] for r in rows)
    assert by_source == ["sources/accounts.csv", "sources/customers.csv"], rows
    names = sorted(r[3] for r in rows)
    assert names == ["ACME Corporation", "Acme Corp"], rows