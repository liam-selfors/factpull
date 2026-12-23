# hotdocs-criterion: sha256:cd76b4fe6a18e6479fd2859f67f086806c0e055dca295c6534815579b6177e99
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


def _record_loader(repo_root):
    base = Path(repo_root) / "gen" / "record-loader"
    flat = base / "record_loader.py"
    path = flat if flat.is_file() else base / "record_loader" / "__init__.py"
    existing = sys.modules.get("record_loader")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "record_loader")


def _write_fake_dmt(tmp_path, template, log):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src)
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _set_template_audit(template, row):
    con = duckdb.connect(str(template))
    try:
        con.execute("DELETE FROM main.dmt_audit")
        con.execute(
            "INSERT INTO main.dmt_audit VALUES (?, ?, CAST(? AS TIMESTAMPTZ))",
            list(row),
        )
    finally:
        con.close()


def _read_db(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        ids = sorted(r[0] for r in con.execute("SELECT invocation_id FROM main.dmt_audit").fetchall())
        t_rows = [r[0] for r in con.execute("SELECT id FROM main.t").fetchall()]
    finally:
        con.close()
    return ids, t_rows


def test_ac_build_021(tmp_path, monkeypatch, capsys):
    repo_root = str(_tool_root())

    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    csv = sources / "t.csv"
    csv.write_text("id\n1\n")
    db_path = tmp_path / "out.duckdb"
    (w / "factpull.toml").write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(db_path)) + "\n"
    )

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
        con.execute(
            "CREATE TABLE main.dmt_audit (invocation_id VARCHAR PRIMARY KEY, "
            "status VARCHAR, started_at TIMESTAMPTZ)"
        )
    finally:
        con.close()
    _set_template_audit(template, ("a", "success", "2026-01-01 00:00:00+00"))

    log = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, template, log)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    rc1 = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out = capsys.readouterr()
    assert rc1 == 0, out.err

    csv.write_text("id\n2\n")
    _set_template_audit(template, ("b", "success", "2026-01-02 00:00:00+00"))
    rc2 = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out = capsys.readouterr()
    assert rc2 == 0, out.err

    csv.write_text("id\n3\n")
    _set_template_audit(template, ("c", "success", "2026-01-03 00:00:00+00"))
    rc3 = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out = capsys.readouterr()
    assert rc3 == 0, out.err

    ids, t_rows = _read_db(db_path)
    assert ids == ["a", "b", "c"]
    assert t_rows == [3]

    # Failing carry
    csv.write_text("id\n4\n")
    _set_template_audit(template, ("d", "success", "2026-01-04 00:00:00+00"))

    record_loader = _record_loader(repo_root)
    stub_log = tmp_path / "carry.log"

    def failing_carry_audit(previous_path, next_path, *, repo_root="."):
        with open(stub_log, "a") as f:
            f.write("carry_audit\n")
        raise record_loader.LoadError("boom")

    monkeypatch.setattr(record_loader, "carry_audit", failing_carry_audit)

    rc4 = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out = capsys.readouterr()
    assert rc4 == 1, out.err
    assert "factpull: load failed: boom" in out.err
    assert stub_log.exists()

    ids, t_rows = _read_db(db_path)
    assert ids == ["a", "b", "c"]
    assert t_rows == [3]
    assert not os.path.exists(str(db_path) + ".next")