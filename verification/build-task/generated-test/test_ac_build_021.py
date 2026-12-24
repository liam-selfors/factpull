# hotdocs-criterion: sha256:0df7be37e85346b5ec2bf446136f39c62965f446b6adcb0fd430b5a47375fce6
import importlib.util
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


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _record_loader_path(repo_root):
    base = Path(repo_root) / "gen" / "record-loader"
    flat = base / "record_loader.py"
    if flat.is_file():
        return flat.resolve()
    return (base / "record_loader" / "__init__.py").resolve()


def _record_loader_modules(repo_root):
    target = _record_loader_path(repo_root)
    found = []
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        try:
            if Path(f).resolve() == target:
                found.append(mod)
        except OSError:
            continue
    if not found:
        found.append(load_module(str(target), "record_loader"))
    return found


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import shutil\n"
        + "import sys\n"
        + "LOG = " + repr(str(log_path)) + "\n"
        + "TEMPLATE = " + repr(str(template_path)) + "\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        + "    path = None\n"
        + "    with open('profiles.yml', encoding='utf-8') as f:\n"
        + "        for line in f:\n"
        + "            s = line.strip()\n"
        + "            if s.startswith('path:'):\n"
        + "                path = s[len('path:'):].strip()\n"
        + "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        + "                    path = path[1:-1]\n"
        + "    if path:\n"
        + "        shutil.copyfile(TEMPLATE, path)\n"
        + "if arg == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _create_template(template_path):
    con = duckdb.connect(str(template_path))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
        con.execute(
            "CREATE TABLE main.dmt_audit (invocation_id VARCHAR PRIMARY KEY, "
            "status VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.dmt_audit VALUES ('a', 'success', TIMESTAMPTZ '2026-01-01 00:00:00+00')"
        )
    finally:
        con.close()


def _replace_template_row(template_path, inv, ts):
    con = duckdb.connect(str(template_path))
    try:
        con.execute("DELETE FROM main.dmt_audit")
        con.execute(
            "INSERT INTO main.dmt_audit VALUES (?, 'success', CAST(? AS TIMESTAMPTZ))",
            [inv, ts],
        )
    finally:
        con.close()


def _read_db(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        audit = con.execute(
            "SELECT invocation_id, status FROM main.dmt_audit ORDER BY invocation_id"
        ).fetchall()
        t_rows = con.execute("SELECT id FROM main.t ORDER BY id").fetchall()
    finally:
        con.close()
    return audit, t_rows


def test_ac_build_021_audit_carried_and_failed_carry_leaves_previous(tmp_path, monkeypatch, capsys):
    repo_root = str(_tool_root())

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    csv_path = w / "sources" / "t.csv"
    csv_path.write_text("id\n1\n", encoding="utf-8")
    duckdb_path = tmp_path / "out.duckdb"
    (w / "factpull.toml").write_text(
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    template_path = tmp_path / "template.duckdb"
    _create_template(template_path)
    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    argv = ["build", "--workspace", str(w)]

    rc1 = build_task.main(list(argv), repo_root=repo_root)
    out = capsys.readouterr()
    assert rc1 == 0, out.err

    csv_path.write_text("id\n2\n", encoding="utf-8")
    _replace_template_row(template_path, "b", "2026-01-02 00:00:00+00")
    rc2 = build_task.main(list(argv), repo_root=repo_root)
    out = capsys.readouterr()
    assert rc2 == 0, out.err

    csv_path.write_text("id\n3\n", encoding="utf-8")
    _replace_template_row(template_path, "c", "2026-01-03 00:00:00+00")
    rc3 = build_task.main(list(argv), repo_root=repo_root)
    out = capsys.readouterr()
    assert rc3 == 0, out.err

    assert log_path.is_file()
    assert "apply" in log_path.read_text(encoding="utf-8").split()

    audit, t_rows = _read_db(duckdb_path)
    assert [r[0] for r in audit] == ["a", "b", "c"]
    assert t_rows == [(3,)]

    # Fourth build: carry_audit fails.
    csv_path.write_text("id\n4\n", encoding="utf-8")
    _replace_template_row(template_path, "d", "2026-01-04 00:00:00+00")

    for mod in _record_loader_modules(repo_root):
        load_error = mod.LoadError

        def make_stub(err_cls):
            def carry_audit(previous_path, next_path, *, repo_root="."):
                raise err_cls("boom")
            return carry_audit

        monkeypatch.setattr(mod, "carry_audit", make_stub(load_error))

    capsys.readouterr()
    rc4 = build_task.main(list(argv), repo_root=repo_root)
    out = capsys.readouterr()
    assert rc4 == 1, out.err
    assert "factpull: load failed: boom" in out.err

    audit, t_rows = _read_db(duckdb_path)
    assert [r[0] for r in audit] == ["a", "b", "c"]
    assert t_rows == [(3,)]
    assert not os.path.exists(str(duckdb_path) + ".next")