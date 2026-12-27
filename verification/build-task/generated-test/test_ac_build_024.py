# hotdocs-criterion: sha256:88c03c7e05621e8a1c4a138f8378754ae19bfc0ee591d2a92f36a511ad76890c
import os
import shutil
import stat
import sys

import duckdb

import build_task


def make_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    fail_path = str(tmp_path / "fail_on.txt")
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "FAIL = " + repr(fail_path) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "fail = ''\n"
        "if os.path.exists(FAIL):\n"
        "    with open(FAIL) as f:\n"
        "        fail = f.read().strip()\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    dest = None\n"
        "    with open('profiles.yml') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                dest = s[len('path:'):].strip().strip(\"'\\\"\")\n"
        "    if dest:\n"
        "        shutil.copyfile(TEMPLATE, dest)\n"
        "if arg == 'test':\n"
        "    if fail == 'test':\n"
        "        print('FAIL some_test (1 violating rows)')\n"
        "        print('Tests: 0 passed, 1 failed, 0 errored')\n"
        "        sys.exit(1)\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "if fail == arg:\n"
        "    sys.stderr.write('fake failure on ' + arg + '\\n')\n"
        "    sys.exit(1)\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), fail_path


def make_workspace(tmp_path):
    ws = tmp_path / "w"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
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
        "duckdb_path = " + '"' + str(db_path).replace("\\", "\\\\") + '"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    template = str(tmp_path / "template.duckdb")
    con = duckdb.connect(template)
    con.execute("CREATE TABLE main.t (id INTEGER)")
    con.close()
    return ws, db_dir, db_path


def setup_first_build(tmp_path, monkeypatch, capsys):
    script, fail_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", script)
    ws, db_dir, db_path = make_workspace(tmp_path)
    rc = build_task.main(["build", "--workspace", str(ws)])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert db_path.is_file()
    return ws, db_dir, db_path, fail_path


def leftover_next(db_dir):
    return [
        n for n in os.listdir(db_dir)
        if n.endswith(".next") or n.endswith(".next.wal")
    ]


def test_failing_dmt_step_keeps_previous_project_and_database(tmp_path, monkeypatch, capsys):
    ws, db_dir, db_path, fail_path = setup_first_build(tmp_path, monkeypatch, capsys)
    project = ws / "model"
    assert project.is_dir()
    (project / "keep.txt").write_text("keep me\n", encoding="utf-8")
    before = db_path.read_bytes()

    for cmd in ["compile", "plan", "apply", "test"]:
        with open(fail_path, "w", encoding="utf-8") as f:
            f.write(cmd + "\n")
        capsys.readouterr()
        rc = build_task.main(["build", "--workspace", str(ws), "--force"])
        out = capsys.readouterr()
        assert rc == 1, (cmd, out.out, out.err)
        if cmd in ("compile", "plan", "apply"):
            assert (project / "keep.txt").is_file(), cmd
            assert db_path.read_bytes() == before, cmd
            assert leftover_next(db_dir) == [], (cmd, os.listdir(db_dir))
        else:
            assert "Build finished with failing tests" in out.out, out.out
            left = [n for n in os.listdir(db_dir) if n.endswith(".next")]
            assert left == [], os.listdir(db_dir)


def test_failing_compile_without_previous_project_leaves_no_project(tmp_path, monkeypatch, capsys):
    ws, db_dir, db_path, fail_path = setup_first_build(tmp_path, monkeypatch, capsys)
    project = ws / "model"
    assert project.is_dir()
    shutil.rmtree(str(project))
    os.remove(str(db_path))
    with open(fail_path, "w", encoding="utf-8") as f:
        f.write("compile\n")
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(ws), "--force"])
    out = capsys.readouterr()
    assert rc == 1, (out.out, out.err)
    assert not os.path.exists(str(project))