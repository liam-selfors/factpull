# hotdocs-criterion: sha256:f5bc16450833bf4c1aca2459b7500ef8da7a3f627c451b96ac25a8d2b67d290b
import json
import os
import shutil
import stat
import sys
from pathlib import Path

import pytest

import build_task


def _write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    fail = tmp_path / "fail_on.txt"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "FAIL = " + repr(str(fail)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip().strip(\"'\\\"\")\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "fail = ''\n"
        "if os.path.exists(FAIL):\n"
        "    with open(FAIL, encoding='utf-8') as fh:\n"
        "        fail = fh.read().strip()\n"
        "if arg == 'test':\n"
        "    if fail == 'test':\n"
        "        print('Tests: 0 passed, 1 failed, 0 errored')\n"
        "        sys.exit(1)\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "if fail == arg:\n"
        "    sys.exit(1)\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, fail


def _setup(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    db_path = db_dir / "f.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + json.dumps(str(db_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    con.execute("CREATE TABLE main.t (id INTEGER)")
    con.close()

    script, fail = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(tmp_path))
    capsys.readouterr()
    assert rc == 0
    assert db_path.exists()
    return w, db_path, db_dir, fail


def _next_files(db_dir):
    return [n for n in os.listdir(db_dir) if n.endswith(".next") or n.endswith(".next.wal")]


def test_failing_dmt_step_keeps_previous_database_and_project(tmp_path, monkeypatch, capsys):
    w, db_path, db_dir, fail = _setup(tmp_path, monkeypatch, capsys)
    project = w / "model"
    assert project.is_dir()
    (project / "keep.txt").write_text("keep me\n", encoding="utf-8")
    before = db_path.read_bytes()

    for cmd in ["compile", "plan", "apply", "test"]:
        fail.write_text(cmd, encoding="utf-8")
        capsys.readouterr()
        rc = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=str(tmp_path))
        out = capsys.readouterr().out
        assert rc == 1, cmd
        if cmd != "test":
            assert (project / "keep.txt").is_file(), cmd
            assert db_path.read_bytes() == before, cmd
            assert _next_files(db_dir) == [], cmd
        else:
            assert "Build finished with failing tests" in out
            assert [n for n in os.listdir(db_dir) if n.endswith(".next")] == []


def test_failing_compile_without_previous_project_leaves_no_project(tmp_path, monkeypatch, capsys):
    w, db_path, db_dir, fail = _setup(tmp_path, monkeypatch, capsys)
    project = w / "model"
    shutil.rmtree(project)
    db_path.unlink()
    wal = Path(str(db_path) + ".wal")
    if wal.exists():
        wal.unlink()

    fail.write_text("compile", encoding="utf-8")
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=str(tmp_path))
    capsys.readouterr()
    assert rc == 1
    assert not project.exists()