# hotdocs-criterion: sha256:03de6e54b5371449a1f8ab4da18f4f5e64a4c4b21c062560188cd324da8f7a27
import json
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def _write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    fail = tmp_path / "fail_on.txt"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os, sys, shutil\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "FAIL = " + repr(str(fail)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "fail = ''\n"
        "if os.path.exists(FAIL):\n"
        "    with open(FAIL) as f:\n"
        "        fail = f.read().strip()\n"
        "if arg == 'test':\n"
        "    if fail == 'test':\n"
        "        print('FAIL some_test (1 violating rows)')\n"
        "        print('Tests: 0 passed, 1 failed, 0 errored')\n"
        "        sys.exit(1)\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "    sys.exit(0)\n"
        "if arg == fail:\n"
        "    print('fake dmt failed on ' + arg, file=sys.stderr)\n"
        "    sys.exit(1)\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, fail


def _setup(tmp_path, monkeypatch):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    db_path = db_dir / "factpull.duckdb"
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
    return w, db_dir, db_path, fail


def _no_next_files(db_dir):
    names = os.listdir(db_dir)
    return [n for n in names if n.endswith(".next") or n.endswith(".next.wal")]


def test_ac_build_024_failed_steps_leave_database_and_project(tmp_path, monkeypatch, capsys):
    w, db_dir, db_path, fail = _setup(tmp_path, monkeypatch)

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert db_path.is_file()

    project = w / "model"
    assert project.is_dir()
    (project / "keep.txt").write_text("keep me\n", encoding="utf-8")
    before = db_path.read_bytes()

    for step in ["compile", "plan", "apply"]:
        fail.write_text(step, encoding="utf-8")
        capsys.readouterr()
        rc = build_task.main(["build", "--workspace", str(w), "--force"])
        assert rc == 1, step
        assert (project / "keep.txt").is_file(), step
        assert db_path.read_bytes() == before, step
        assert _no_next_files(db_dir) == [], step

    fail.write_text("test", encoding="utf-8")
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w), "--force"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "Build finished with failing tests" in out
    assert [n for n in os.listdir(db_dir) if n.endswith(".next")] == []


def test_ac_build_024_no_previous_project_stays_deleted(tmp_path, monkeypatch, capsys):
    w, db_dir, db_path, fail = _setup(tmp_path, monkeypatch)

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    project = w / "model"
    assert project.is_dir()
    import shutil
    shutil.rmtree(project)
    db_path.unlink()
    wal = Path(str(db_path) + ".wal")
    if wal.exists():
        wal.unlink()

    fail.write_text("compile", encoding="utf-8")
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w), "--force"])
    assert rc == 1
    assert not project.exists()