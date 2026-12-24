# hotdocs-criterion: sha256:17d074e31e93c2e46d0746b1f36c2cebf3a84c8a8b495c14bb5e3d8733c27355
import os
import shutil
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def _write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    fail = tmp_path / "fail_on.txt"
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "FAIL = " + repr(str(fail)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    path = s[len('path:'):].strip()\n"
        "                    if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        "                        path = path[1:-1]\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "fail = ''\n"
        "if os.path.exists(FAIL):\n"
        "    with open(FAIL) as f:\n"
        "        fail = f.read().strip()\n"
        "if arg == 'test':\n"
        "    if fail == 'test':\n"
        "        print('Tests: 0 passed, 1 failed, 0 errored')\n"
        "        sys.exit(1)\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "    sys.exit(0)\n"
        "if fail and arg == fail:\n"
        "    print(arg + ' failed')\n"
        "    sys.exit(1)\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, fail


def _make_template(tmp_path):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()


def _setup(tmp_path, monkeypatch):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    db = w / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + repr(str(db)).replace("'", "\"") + "\n"
    )
    # Use a TOML literal string to avoid escape issues with the path
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = '" + str(db) + "'\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    _make_template(tmp_path)
    script, fail = _write_fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(script))
    return w, db, w / "model", fail


def _next_files(folder):
    return [
        n for n in os.listdir(folder)
        if n.endswith(".next") or n.endswith(".next.wal")
    ]


def test_ac_build_024_failure_keeps_previous_database_and_project(tmp_path, monkeypatch, capsys):
    w, db, project, fail = _setup(tmp_path, monkeypatch)

    assert build_task.main(["build", "--workspace", str(w)]) == 0
    assert db.is_file()
    assert project.is_dir()

    (project / "keep.txt").write_text("keep\n", encoding="utf-8")
    db_bytes = db.read_bytes()
    capsys.readouterr()

    for cmd in ["compile", "plan", "apply"]:
        fail.write_text(cmd, encoding="utf-8")
        rc = build_task.main(["build", "--workspace", str(w), "--force"])
        capsys.readouterr()
        assert rc == 1, cmd
        assert (project / "keep.txt").is_file(), cmd
        assert db.read_bytes() == db_bytes, cmd
        assert _next_files(db.parent) == [], cmd

    fail.write_text("test", encoding="utf-8")
    rc = build_task.main(["build", "--workspace", str(w), "--force"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "Build finished with failing tests" in out
    assert [n for n in os.listdir(db.parent) if n.endswith(".next")] == []
    assert db.is_file()


def test_ac_build_024_no_previous_project_stays_deleted(tmp_path, monkeypatch, capsys):
    w, db, project, fail = _setup(tmp_path, monkeypatch)

    assert build_task.main(["build", "--workspace", str(w)]) == 0
    assert project.is_dir()

    shutil.rmtree(project)
    db.unlink()
    wal = Path(str(db) + ".wal")
    if wal.exists():
        wal.unlink()
    capsys.readouterr()

    fail.write_text("compile", encoding="utf-8")
    rc = build_task.main(["build", "--workspace", str(w), "--force"])
    capsys.readouterr()
    assert rc == 1
    assert not project.exists()