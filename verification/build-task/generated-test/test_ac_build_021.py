# hotdocs-criterion: sha256:5eb0fd1322a465643faf381450c73736804817bf800cc169f7b9fcbe79d59259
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


def _record_loader():
    repo_root = Path(os.getcwd())
    base = repo_root / "gen" / "record-loader"
    if not base.is_dir():
        gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
        base = gen / "record-loader"
    path = base / "record_loader.py"
    if not path.is_file():
        path = base / "record_loader" / "__init__.py"
    existing = sys.modules.get("record_loader")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "record_loader")


def _write_fake_dmt(tmp_path, log, template):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "log = " + repr(str(log)) + "\n"
        "template = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(template):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                path = v\n"
        "    if path:\n"
        "        shutil.copyfile(template, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _set_audit(template, row):
    con = duckdb.connect(str(template))
    try:
        con.execute("DELETE FROM main.dmt_audit")
        con.execute(
            "INSERT INTO main.dmt_audit VALUES (?, ?, CAST(? AS TIMESTAMPTZ))",
            list(row),
        )
    finally:
        con.close()


def _read(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        audit = [r[0] for r in con.execute(
            "SELECT invocation_id FROM main.dmt_audit ORDER BY invocation_id").fetchall()]
        t = con.execute("SELECT id FROM main.t ORDER BY id").fetchall()
    finally:
        con.close()
    return audit, t


def test_ac_build_021(tmp_path, monkeypatch, capsys):
    record_loader = _record_loader()

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    csv = w / "sources" / "t.csv"
    csv.write_text("id\n1\n", encoding="utf-8")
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

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
        con.execute(
            "CREATE TABLE main.dmt_audit (invocation_id VARCHAR PRIMARY KEY, "
            "status VARCHAR, started_at TIMESTAMPTZ)")
    finally:
        con.close()
    _set_audit(template, ("a", "success", "2026-01-01 00:00:00+00"))

    log = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    argv = ["build", "--workspace", str(w)]

    assert build_task.main(argv) == 0

    csv.write_text("id\n2\n", encoding="utf-8")
    _set_audit(template, ("b", "success", "2026-01-02 00:00:00+00"))
    assert build_task.main(argv) == 0

    csv.write_text("id\n3\n", encoding="utf-8")
    _set_audit(template, ("c", "success", "2026-01-03 00:00:00+00"))
    assert build_task.main(argv) == 0

    audit, t = _read(duckdb_path)
    assert audit == ["a", "b", "c"]
    assert t == [(3,)]

    csv.write_text("id\n4\n", encoding="utf-8")
    _set_audit(template, ("d", "success", "2026-01-04 00:00:00+00"))

    def carry_audit(previous_path, next_path, *, repo_root="."):
        raise record_loader.LoadError("boom")

    monkeypatch.setattr(record_loader, "carry_audit", carry_audit)

    capsys.readouterr()
    rc = build_task.main(argv)
    err = capsys.readouterr().err
    assert rc == 1
    assert "factpull: load failed: boom" in err

    audit, t = _read(duckdb_path)
    assert audit == ["a", "b", "c"]
    assert t == [(3,)]
    assert not os.path.exists(str(duckdb_path) + ".next")