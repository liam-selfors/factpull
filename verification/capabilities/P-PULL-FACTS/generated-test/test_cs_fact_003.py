# hotdocs-criterion: sha256:4409f867429c002145f5740d44aabcfc651ed30445ede9660451a012b5d76d2c
import importlib.util
import os
import re
import subprocess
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


def gen_dir():
    return next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")


def module_path(slug):
    base = gen_dir() / slug
    name = slug.replace("-", "_")
    flat = base / (name + ".py")
    if flat.is_file():
        return flat
    return base / name / "__init__.py"


def test_cs_fact_003_build_joins_two_spellings_of_one_organization(tmp_path):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "the real dmt command is missing at " + dmt

    gen = gen_dir()
    tool_root = str(gen.parent)

    fp_config = load_module(str(module_path("fp-config")), "fp_config")

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)

    text = fp_config.default_config_text()
    new_text, count = re.subn(
        r'(?m)^(\s*provider\s*=\s*)"[^"\n]*"', lambda m: m.group(1) + '"none"', text
    )
    assert count >= 1, "default config has no model provider line to set"
    (ws / "factpull.toml").write_text(new_text, encoding="utf-8")

    (ws / "sources" / "customers.csv").write_text(
        "customer_id,company\n1,ACME Corporation\n", encoding="utf-8"
    )
    (ws / "sources" / "accounts.csv").write_text(
        "account_id,company_name\nA-1,Acme Corp\n", encoding="utf-8"
    )

    build_path = str(module_path("build-task"))
    script = (
        "import importlib.util, sys\n"
        "spec = importlib.util.spec_from_file_location('build_task', " + repr(build_path) + ")\n"
        "module = importlib.util.module_from_spec(spec)\n"
        "sys.modules['build_task'] = module\n"
        "spec.loader.exec_module(module)\n"
        "code = module.main(['build', '--workspace', " + repr(str(ws)) + "], repo_root=" + repr(tool_root) + ")\n"
        "sys.exit(0 if code is None else int(code))\n"
    )
    script_path = tmp_path / "run_build.py"
    script_path.write_text(script, encoding="utf-8")

    env = dict(os.environ)
    env["FACTPULL_DMT"] = dmt
    proc = subprocess.run(
        [sys.executable, str(script_path)],
        cwd=str(ws),
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
    )
    assert proc.returncode == 0, "build failed:\nstdout:\n" + proc.stdout + "\nstderr:\n" + proc.stderr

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
        assert len(orgs) == 1, orgs
        party_id, _name, members = orgs[0]
        assert int(members) == 2

        member_rows = con.execute(
            "SELECT member_kind, member_ref, source_id FROM main.party_member WHERE party_id = ?",
            [party_id],
        ).fetchall()
    finally:
        con.close()

    assert len(member_rows) == 2, member_rows
    assert all(r[0] == "table_row" for r in member_rows), member_rows
    assert sorted(r[2] for r in member_rows) == ["sources/accounts.csv", "sources/customers.csv"]