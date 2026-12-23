# hotdocs-criterion: sha256:162ddb77b1bdbc606ae4554d7f0067d025c3767cedaca8dd7182b8c493fc60b6
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _dep_path(repo_root, slug):
    module_name = slug.replace("-", "_")
    base = Path(repo_root) / "gen" / slug
    if not base.is_dir():
        base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _dependency_module(repo_root, slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(repo_root, slug).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _write_fake_dmt(tmp_path, log_path, template_path):
    lines = [
        "#!" + sys.executable,
        "import json",
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + chr(10))",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as pf:",
        "        for line in pf:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[5:].strip()",
        "                if len(v) >= 2 and v[0] == chr(39) and v[-1] == chr(39):",
        "                    v = v[1:-1].replace(chr(39) * 2, chr(39))",
        "                elif len(v) >= 2 and v[0] == chr(34) and v[-1] == chr(34):",
        "                    v = json.loads(v)",
        "                target = v",
        "    if target:",
        "        if os.path.exists(target):",
        "            os.remove(target)",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'plan':",
        "    os.makedirs('target', exist_ok=True)",
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as pf:",
        "        json.dump({'steps': []}, pf)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script = tmp_path / "fake_dmt.py"
    script.write_text("\n".join(lines), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _set_template_audit(template_path, invocation_id, started_at):
    con = duckdb.connect(str(template_path))
    try:
        con.execute("DELETE FROM main.dmt_audit")
        con.execute(
            "INSERT INTO main.dmt_audit VALUES ("
            + repr(invocation_id)
            + ", 'success', TIMESTAMPTZ "
            + repr(started_at)
            + ")"
        )
    finally:
        con.close()


def _read_state(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        audit = [r[0] for r in con.execute(
            "SELECT invocation_id FROM main.dmt_audit ORDER BY invocation_id").fetchall()]
        t_rows = sorted(tuple(r) for r in con.execute("SELECT id FROM main.t").fetchall())
    finally:
        con.close()
    return audit, t_rows


def test_ac_build_021_carry_audit_across_builds_and_failure_keeps_previous(tmp_path, monkeypatch, capsys):
    repo_root = str(_gen_dir().parent)

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    csv_path = w / "sources" / "t.csv"
    csv_path.write_text("id\n1\n", encoding="utf-8")
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
        con.execute(
            "CREATE TABLE main.dmt_audit (invocation_id VARCHAR PRIMARY KEY, "
            "status VARCHAR, started_at TIMESTAMPTZ)"
        )
    finally:
        con.close()
    _set_template_audit(template_path, "a", "2026-01-01 00:00:00+00")

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    argv = ["build", "--workspace", str(w)]

    rc1 = build_task.main(list(argv), repo_root=repo_root)
    assert rc1 == 0, capsys.readouterr()

    csv_path.write_text("id\n2\n", encoding="utf-8")
    _set_template_audit(template_path, "b", "2026-01-02 00:00:00+00")
    rc2 = build_task.main(list(argv), repo_root=repo_root)
    assert rc2 == 0, capsys.readouterr()

    csv_path.write_text("id\n3\n", encoding="utf-8")
    _set_template_audit(template_path, "c", "2026-01-03 00:00:00+00")
    rc3 = build_task.main(list(argv), repo_root=repo_root)
    assert rc3 == 0, capsys.readouterr()

    audit, t_rows = _read_state(duckdb_path)
    assert audit == ["a", "b", "c"]
    assert t_rows == [(3,)]

    # Failure phase
    csv_path.write_text("id\n4\n", encoding="utf-8")
    _set_template_audit(template_path, "d", "2026-01-04 00:00:00+00")

    record_loader = _dependency_module(repo_root, "record-loader")
    load_error = record_loader.LoadError

    def failing_carry_audit(previous_path, next_path, *, repo_root="."):
        raise load_error("boom")

    monkeypatch.setattr(record_loader, "carry_audit", failing_carry_audit)

    capsys.readouterr()
    rc4 = build_task.main(list(argv), repo_root=repo_root)
    captured = capsys.readouterr()
    assert rc4 == 1, captured
    assert "factpull: load failed: boom" in captured.err

    audit, t_rows = _read_state(duckdb_path)
    assert audit == ["a", "b", "c"]
    assert t_rows == [(3,)]
    assert not os.path.exists(str(duckdb_path) + ".next")