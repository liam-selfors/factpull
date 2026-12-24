# hotdocs-criterion: sha256:cdbe60375a135a5521e1f1b14e7092cf6ba84a96e321094ed8cff16405b2bc2f
import os
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = (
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
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(str(script), 0o755)
    return script


def _compile_count(log_path):
    if not log_path.exists():
        return 0
    lines = log_path.read_text(encoding="utf-8").splitlines()
    return sum(1 for line in lines if line.strip() == "compile")


def test_ac_build_025_each_deleted_artifact_forces_full_build(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [" + repr("sources") + "]\n"
        "\n"
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[output]\n"
        "target = " + repr("duckdb") + "\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    repo_root = str(tmp_path)
    argv = ["build", "--workspace", str(w)]

    rc = build_task.main(list(argv), repo_root=repo_root)
    first = capsys.readouterr()
    assert rc == 0, first.out + first.err
    count = _compile_count(log_path)
    assert count == 1

    def delete_state():
        os.remove(str(w / ".factpull" / "state.json"))

    def delete_build_json():
        os.remove(str(w / ".factpull" / "build.json"))

    def delete_database():
        os.remove(str(duckdb_path))
        wal = str(duckdb_path) + ".wal"
        if os.path.exists(wal):
            os.remove(wal)

    for delete in (delete_state, delete_build_json, delete_database):
        delete()
        rc = build_task.main(list(argv), repo_root=repo_root)
        captured = capsys.readouterr()
        assert rc == 0, captured.out + captured.err
        assert "Nothing changed since the last build" not in captured.out
        new_count = _compile_count(log_path)
        assert new_count == count + 1, (delete.__name__, new_count, count)
        count = new_count