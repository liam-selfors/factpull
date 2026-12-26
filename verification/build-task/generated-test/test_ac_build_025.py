# hotdocs-criterion: sha256:bf0c5b8f62fd835effff539b39498a6b30dce2f6a0f68c5e257337e3bfc4f5ff
import json
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path, template


def _compile_count(log_path):
    if not log_path.exists():
        return 0
    lines = log_path.read_text(encoding="utf-8").splitlines()
    return sum(1 for line in lines if line == "compile")


def test_ac_build_025(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    db_path = tmp_path / "factpull.duckdb"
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

    script, log_path, template = _write_fake_dmt(tmp_path)
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    monkeypatch.setenv("FACTPULL_DMT", str(script))
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    capsys.readouterr()
    assert rc == 0
    assert db_path.exists()

    count = _compile_count(log_path)
    assert count == 1

    def delete_state():
        os.remove(str(w / ".factpull" / "state.json"))

    def delete_build_json():
        os.remove(str(w / ".factpull" / "build.json"))

    def delete_db():
        os.remove(str(db_path))
        wal = str(db_path) + ".wal"
        if os.path.exists(wal):
            os.remove(wal)

    for label, action in (
        ("state.json", delete_state),
        ("build.json", delete_build_json),
        ("database", delete_db),
    ):
        action()
        rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
        out = capsys.readouterr().out
        assert rc == 0, label
        assert "Nothing changed since the last build" not in out, label
        new_count = _compile_count(log_path)
        assert new_count == count + 1, label
        count = new_count