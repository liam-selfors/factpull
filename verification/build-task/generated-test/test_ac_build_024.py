# hotdocs-criterion: sha256:8abfecb1e4659eb9f3edd52ce9b4ea315666933ae316297a04573688a22f7eb6
import os
import shlex
import shutil
import stat
import sys

import duckdb

import build_task


def make_template(tmp_path):
    path = str(tmp_path / "template.duckdb")
    con = duckdb.connect(path)
    con.execute("CREATE TABLE main.t (id INTEGER)")
    con.close()
    return path


def make_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    fail_file = str(tmp_path / "fail_on.txt")
    script_path = str(tmp_path / "fake_dmt.py")
    lines = [
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(log_path),
        "TEMPLATE = " + repr(template),
        "FAIL = " + repr(fail_file),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip()",
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):",
        "                    target = target[1:-1]",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "fail_on = ''",
        "if os.path.exists(FAIL):",
        "    with open(FAIL, encoding='utf-8') as f:",
        "        fail_on = f.read().strip()",
        "if arg == 'test':",
        "    if fail_on == 'test':",
        "        print('FAIL some_test (1 violating rows)')",
        "        print('Tests: 0 passed, 1 failed, 0 errored')",
        "        sys.exit(1)",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "    sys.exit(0)",
        "if arg == fail_on:",
        "    sys.stderr.write('fake dmt failing on ' + arg + '\\n')",
        "    sys.exit(1)",
        "sys.exit(0)",
        "",
    ]
    with open(script_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    wrapper = str(tmp_path / "fake_dmt")
    with open(wrapper, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\n")
        f.write("exec " + shlex.quote(sys.executable) + " " + shlex.quote(script_path) + ' "$@"\n')
    os.chmod(wrapper, os.stat(wrapper).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return wrapper, fail_file


def make_workspace(tmp_path):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    with open(str(w / "factpull.toml"), "w", encoding="utf-8") as f:
        f.write("[model]\n")
        f.write('provider = "none"\n')
        f.write("\n[output]\n")
        f.write('target = "duckdb"\n')
        f.write('duckdb_path = "factpull.duckdb"\n')
        f.write('project_dir = "model"\n')
    with open(str(w / "sources" / "t.csv"), "w", encoding="utf-8") as f:
        f.write("id\n1\n")
    return str(w)


def set_fail(fail_file, cmd):
    with open(fail_file, "w", encoding="utf-8") as f:
        f.write(cmd)


def clear_fail(fail_file):
    if os.path.exists(fail_file):
        os.remove(fail_file)


def setup_built(tmp_path, monkeypatch, capsys):
    make_template(tmp_path)
    wrapper, fail_file = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", wrapper)
    w = make_workspace(tmp_path)
    clear_fail(fail_file)
    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr()
    assert rc == 0, out.out + "\n" + out.err
    return w, fail_file


def test_ac_build_024_failure_keeps_previous_database_and_project(tmp_path, monkeypatch, capsys):
    w, fail_file = setup_built(tmp_path, monkeypatch, capsys)
    db_path = os.path.join(w, "factpull.duckdb")
    project_dir = os.path.join(w, "model")
    assert os.path.isfile(db_path)
    assert os.path.isdir(project_dir)

    with open(os.path.join(project_dir, "keep.txt"), "w", encoding="utf-8") as f:
        f.write("keep\n")
    with open(db_path, "rb") as f:
        noted = f.read()

    db_dir = os.path.dirname(db_path)

    for cmd in ["compile", "plan", "apply"]:
        set_fail(fail_file, cmd)
        rc = build_task.main(["build", "--workspace", w, "--force"])
        out = capsys.readouterr()
        assert rc == 1, cmd + ": " + out.out + "\n" + out.err
        assert os.path.isfile(os.path.join(project_dir, "keep.txt")), cmd
        with open(db_path, "rb") as f:
            assert f.read() == noted, cmd
        leftovers = [
            name for name in os.listdir(db_dir)
            if name.endswith(".next") or name.endswith(".next.wal")
        ]
        assert leftovers == [], cmd + ": " + repr(leftovers)

    set_fail(fail_file, "test")
    rc = build_task.main(["build", "--workspace", w, "--force"])
    out = capsys.readouterr()
    assert rc == 1, out.out + "\n" + out.err
    assert "Build finished with failing tests" in out.out
    leftovers = [name for name in os.listdir(db_dir) if name.endswith(".next")]
    assert leftovers == [], repr(leftovers)


def test_ac_build_024_failure_without_previous_project_leaves_none(tmp_path, monkeypatch, capsys):
    w, fail_file = setup_built(tmp_path, monkeypatch, capsys)
    db_path = os.path.join(w, "factpull.duckdb")
    project_dir = os.path.join(w, "model")

    shutil.rmtree(project_dir)
    os.remove(db_path)
    if os.path.exists(db_path + ".wal"):
        os.remove(db_path + ".wal")

    set_fail(fail_file, "compile")
    rc = build_task.main(["build", "--workspace", w, "--force"])
    out = capsys.readouterr()
    assert rc == 1, out.out + "\n" + out.err
    assert not os.path.exists(project_dir)