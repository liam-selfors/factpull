# hotdocs-criterion: sha256:ef8389446f4a7d4f4711e968f1005483a05445567a3a934d0fa28a10f193bdc6
import json
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path, template_path):
    script_path = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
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
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def _compile_count(log_path):
    if not log_path.exists():
        return 0
    lines = log_path.read_text(encoding="utf-8").splitlines()
    return sum(1 for line in lines if line == "compile")


def test_ac_build_025_each_up_to_date_condition_forces_a_full_build(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    db_path = tmp_path / "w.duckdb"
    toml_text = (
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
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    monkeypatch.chdir(tmp_path)

    argv = ["build", "--workspace", str(workspace)]

    rc = build_task.main(list(argv), repo_root=str(repo_root))
    out = capsys.readouterr()
    assert rc == 0, out.out + "\n" + out.err
    assert db_path.exists()

    factpull_dir = workspace / ".factpull"
    state_json = factpull_dir / "state.json"
    build_json = factpull_dir / "build.json"
    assert state_json.exists()
    assert build_json.exists()

    deletions = [state_json, build_json, db_path]
    for target in deletions:
        assert target.exists(), str(target)
        os.remove(target)
        before = _compile_count(log_path)
        rc = build_task.main(list(argv), repo_root=str(repo_root))
        out = capsys.readouterr()
        assert rc == 0, "after deleting " + str(target) + ":\n" + out.out + "\n" + out.err
        assert "Nothing changed since the last build" not in out.out
        assert "Nothing changed since the last build" not in out.err
        after = _compile_count(log_path)
        assert after == before + 1, "after deleting " + str(target)