# hotdocs-criterion: sha256:eb88cf6dcec34ba4343e3027874b1f49cabd8993c51615e77d709c0d02954b5e
import os
import shutil
import stat
import sys

import pytest

import build_task


def _write_fake_dmt(tmp_path):
    log = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    fail = str(tmp_path / "fail_on.txt")
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(log),
        "TEMPLATE = " + repr(template),
        "FAIL = " + repr(fail),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    path = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                path = s[len('path:'):].strip().strip(chr(39) + chr(34))",
        "    if path:",
        "        shutil.copyfile(TEMPLATE, path)",
        "fail_on = None",
        "if os.path.exists(FAIL):",
        "    with open(FAIL, encoding='utf-8') as f:",
        "        fail_on = f.read().strip()",
        "if arg == 'test':",
        "    if fail_on == 'test':",
        "        print('FAIL some_test (1 violating rows)')",
        "        print('Tests: 0 passed, 1 failed, 0 errored')",
        "        sys.exit(1)",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "if fail_on is not None and fail_on == arg:",
        "    sys.exit(1)",
        "sys.exit(0)",
    ]
    script = tmp_path / "fake_dmt"
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), fail


def _setup(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    db_path = str(w / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + repr(db_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = str(tmp_path / "template.duckdb")
    con = duckdb.connect(template)
    con.execute("CREATE TABLE main.t (id INTEGER)")
    con.close()

    script, fail = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", script)

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(tmp_path))
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert os.path.isfile(db_path)
    return w, db_path, fail


def _next_files(folder):
    return [n for n in os.listdir(folder) if n.endswith(".next") or n.endswith(".next.wal")]


def test_failures_keep_project_and_database(tmp_path, monkeypatch, capsys):
    w, db_path, fail = _setup(tmp_path, monkeypatch, capsys)
    project_dir = w / "model"
    assert project_dir.is_dir()
    (project_dir / "keep.txt").write_text("keep me\n", encoding="utf-8")
    with open(db_path, "rb") as f:
        noted = f.read()
    db_folder = os.path.dirname(db_path)

    for cmd in ["compile", "plan", "apply", "test"]:
        with open(fail, "w", encoding="utf-8") as f:
            f.write(cmd)
        capsys.readouterr()
        rc = build_task.main(
            ["build", "--workspace", str(w), "--force"], repo_root=str(tmp_path)
        )
        out = capsys.readouterr()
        assert rc == 1, cmd + ": " + out.out + out.err
        if cmd in ("compile", "plan", "apply"):
            assert (project_dir / "keep.txt").is_file(), cmd
            with open(db_path, "rb") as f:
                assert f.read() == noted, cmd
            assert _next_files(db_folder) == [], cmd
        else:
            assert "Build finished with failing tests" in out.out
            assert [n for n in os.listdir(db_folder) if n.endswith(".next")] == []


def test_compile_failure_without_previous_project(tmp_path, monkeypatch, capsys):
    w, db_path, fail = _setup(tmp_path, monkeypatch, capsys)
    project_dir = w / "model"
    shutil.rmtree(str(project_dir))
    os.remove(db_path)
    with open(fail, "w", encoding="utf-8") as f:
        f.write("compile")
    capsys.readouterr()
    rc = build_task.main(
        ["build", "--workspace", str(w), "--force"], repo_root=str(tmp_path)
    )
    out = capsys.readouterr()
    assert rc == 1, out.out + out.err
    assert not os.path.exists(str(project_dir))