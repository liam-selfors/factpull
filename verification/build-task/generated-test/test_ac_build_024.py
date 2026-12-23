# hotdocs-criterion: sha256:663c5552275e3853c1cab86d6989f644d1715c05ec5db112500fdbdff51cc63b
import json
import os
import shutil
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    failfile = tmp_path / "fail_on.txt"
    script = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os, sys, shutil",
        "LOG = " + repr(str(log)),
        "TEMPLATE = " + repr(str(template)),
        "FAILFILE = " + repr(str(failfile)),
        "args = sys.argv[1:]",
        "first = args[0] if args else ''",
        "with open(LOG, 'a') as f:",
        "    f.write(first + '\\n')",
        "if first == 'apply' and os.path.exists(TEMPLATE):",
        "    path = None",
        "    if os.path.exists('profiles.yml'):",
        "        with open('profiles.yml', encoding='utf-8') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    path = s[len('path:'):].strip().strip('\"').strip(\"'\")",
        "    if path:",
        "        shutil.copyfile(TEMPLATE, path)",
        "fail = ''",
        "if os.path.exists(FAILFILE):",
        "    with open(FAILFILE, encoding='utf-8') as f:",
        "        fail = f.read().strip()",
        "if first == 'test':",
        "    if fail == 'test':",
        "        print('Tests: 0 passed, 1 failed, 0 errored')",
        "        sys.exit(1)",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "    sys.exit(0)",
        "if fail == first:",
        "    sys.exit(1)",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, failfile, log


def _setup(tmp_path, monkeypatch):
    import duckdb

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    db_path = out / "factpull.duckdb"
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

    script, failfile, log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    return w, out, db_path, failfile


def _next_files(folder):
    return [
        n for n in os.listdir(folder)
        if n.endswith(".next") or n.endswith(".next.wal")
    ]


def test_ac_build_024_failure_leaves_previous_database_and_project(tmp_path, monkeypatch, capsys):
    w, out, db_path, failfile = _setup(tmp_path, monkeypatch)

    rc = build_task.main(["build", "--workspace", str(w)])
    capsys.readouterr()
    assert rc == 0
    assert db_path.is_file()

    project_dir = w / "model"
    assert project_dir.is_dir()
    (project_dir / "keep.txt").write_text("keep me\n", encoding="utf-8")
    before = db_path.read_bytes()

    for cmd in ["compile", "plan", "apply", "test"]:
        failfile.write_text(cmd, encoding="utf-8")
        rc = build_task.main(["build", "--workspace", str(w), "--force"])
        captured = capsys.readouterr()
        assert rc == 1, (cmd, captured.out, captured.err)
        if cmd in ("compile", "plan", "apply"):
            assert (project_dir / "keep.txt").is_file(), cmd
            assert db_path.read_bytes() == before, cmd
            assert _next_files(out) == [], (cmd, os.listdir(out))
        else:
            assert "Build finished with failing tests" in captured.out
            assert [n for n in os.listdir(out) if n.endswith(".next")] == [], os.listdir(out)


def test_ac_build_024_failure_without_previous_project_leaves_none(tmp_path, monkeypatch, capsys):
    w, out, db_path, failfile = _setup(tmp_path, monkeypatch)

    rc = build_task.main(["build", "--workspace", str(w)])
    capsys.readouterr()
    assert rc == 0

    project_dir = w / "model"
    shutil.rmtree(project_dir)
    os.remove(db_path)
    wal = str(db_path) + ".wal"
    if os.path.exists(wal):
        os.remove(wal)

    failfile.write_text("compile", encoding="utf-8")
    rc = build_task.main(["build", "--workspace", str(w), "--force"])
    captured = capsys.readouterr()
    assert rc == 1, (captured.out, captured.err)
    assert not project_dir.exists()