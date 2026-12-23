# hotdocs-criterion: sha256:f6bfdf84f9af3350b8e2ee26cb708db1dbda9314bcbb56232f805f6d750d5b94
import json
import os
import stat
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
        "    path = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    v = s[len('path:'):].strip()\n"
        "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                        v = v[1:-1]\n"
        "                    path = v\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _compile_count(log_path):
    if not log_path.exists():
        return 0
    lines = log_path.read_text(encoding="utf-8").splitlines()
    return sum(1 for line in lines if line == "compile")


def test_ac_build_025(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_bytes(b"id\n1\n")
    db_path = tmp_path / "out.duckdb"
    toml = (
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

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)])
    first = capsys.readouterr()
    assert rc == 0, first.out + first.err
    assert _compile_count(log_path) == 1

    state = w / ".factpull" / "state.json"
    build_json = w / ".factpull" / "build.json"
    assert state.exists()
    assert build_json.exists()
    assert db_path.exists()

    def delete_state():
        os.remove(state)

    def delete_build_json():
        os.remove(build_json)

    def delete_db():
        os.remove(db_path)
        wal = str(db_path) + ".wal"
        if os.path.exists(wal):
            os.remove(wal)

    for delete in (delete_state, delete_build_json, delete_db):
        before = _compile_count(log_path)
        delete()
        rc = build_task.main(["build", "--workspace", str(w)])
        captured = capsys.readouterr()
        assert rc == 0, delete.__name__ + ": " + captured.out + captured.err
        assert "Nothing changed since the last build" not in captured.out, delete.__name__
        assert _compile_count(log_path) == before + 1, delete.__name__