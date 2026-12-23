# hotdocs-criterion: sha256:c198dd5a917ab373805a292d0dbd40bb5e21f6c02498810f6088caff872bb263
import importlib.util
import json
import os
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


def _record_loader_path():
    base = _gen_dir() / "record-loader"
    flat = base / "record_loader.py"
    if flat.is_file():
        return flat
    return base / "record_loader" / "__init__.py"


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        "                    path = path[1:-1]\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(str(script), 0o755)
    return script


def _set_template_row(template_path, inv, status, started):
    con = duckdb.connect(str(template_path))
    try:
        con.execute("DELETE FROM main.dmt_audit")
        con.execute(
            "INSERT INTO main.dmt_audit VALUES (?, ?, CAST(? AS TIMESTAMPTZ))",
            [inv, status, started],
        )
    finally:
        con.close()


def _audit_ids(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT invocation_id FROM main.dmt_audit ORDER BY invocation_id"
        ).fetchall()
    finally:
        con.close()
    return [r[0] for r in rows]


def _t_rows(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute("SELECT id FROM main.t ORDER BY id").fetchall()
    finally:
        con.close()
    return [tuple(r) for r in rows]


def test_ac_build_021_audit_carried_and_failed_carry_leaves_previous(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "t.csv"
    csv_path.write_text("id\n1\n", encoding="utf-8")

    duckdb_path = tmp_path / "out.duckdb"
    (w / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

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
    _set_template_row(template_path, "a", "success", "2026-01-01 00:00:00+00")

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    repo_root = str(_gen_dir().parent)
    argv = ["build", "--workspace", str(w)]

    rc1 = build_task.main(list(argv), repo_root=repo_root)
    assert rc1 == 0, capsys.readouterr().err

    csv_path.write_text("id\n2\n", encoding="utf-8")
    _set_template_row(template_path, "b", "success", "2026-01-02 00:00:00+00")
    rc2 = build_task.main(list(argv), repo_root=repo_root)
    assert rc2 == 0, capsys.readouterr().err

    csv_path.write_text("id\n3\n", encoding="utf-8")
    _set_template_row(template_path, "c", "success", "2026-01-03 00:00:00+00")
    rc3 = build_task.main(list(argv), repo_root=repo_root)
    assert rc3 == 0, capsys.readouterr().err

    assert _audit_ids(duckdb_path) == ["a", "b", "c"]
    assert _t_rows(duckdb_path) == [(3,)]

    # Failing carry_audit on the fourth build.
    csv_path.write_text("id\n4\n", encoding="utf-8")
    _set_template_row(template_path, "d", "success", "2026-01-04 00:00:00+00")

    rl_path = _record_loader_path().resolve()
    targets = []
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        try:
            if Path(f).resolve() == rl_path:
                targets.append(mod)
        except OSError:
            continue
    if not targets:
        targets.append(load_module(str(rl_path), "record_loader"))

    for mod in targets:
        load_error = mod.LoadError

        def stub(previous_path, next_path, *, repo_root=".", _err=load_error):
            raise _err("boom")

        monkeypatch.setattr(mod, "carry_audit", stub)

    capsys.readouterr()
    rc4 = build_task.main(list(argv), repo_root=repo_root)
    err = capsys.readouterr().err
    assert rc4 == 1, err
    assert "factpull: load failed: boom" in err

    assert _audit_ids(duckdb_path) == ["a", "b", "c"]
    assert _t_rows(duckdb_path) == [(3,)]
    assert not os.path.exists(str(duckdb_path) + ".next")