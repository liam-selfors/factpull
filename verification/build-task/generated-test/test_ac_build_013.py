# hotdocs-criterion: sha256:9c1df3bae65b8d999f4623534960bec0e50caa2e4aef85e131f6b8c783af74a7
import hashlib
import json
import os
import stat
import sys

import pytest

import build_task

duckdb = pytest.importorskip("duckdb")

FOUR = ["compile", "plan", "apply", "test"]


def read_log(log):
    if not os.path.exists(log):
        return []
    with open(log, encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


def write_fake_dmt(path, log, template):
    script = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + chr(10))\n"
        "if arg == 'apply':\n"
        "    template = " + repr(str(template)) + "\n"
        "    if os.path.exists(template) and os.path.exists('profiles.yml'):\n"
        "        target = None\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip().strip(chr(39) + chr(34))\n"
        "        if target:\n"
        "            shutil.copyfile(template, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    with open(path, "w", encoding="utf-8") as f:
        f.write(script)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_ac_build_013_up_to_date_and_rebuild_triggers(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt"
    write_fake_dmt(str(dmt), str(log), str(template))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    ws = str(w)

    # First build
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()

    # Second build: up to date
    assert build_task.main(["build", "--workspace", ws]) == 0
    out = capsys.readouterr().out
    assert out.splitlines() == ["Nothing changed since the last build"]
    assert read_log(str(log)) == FOUR

    build_json = w / ".factpull" / "build.json"
    data = json.loads(build_json.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    expected_sha = hashlib.sha256((w / "factpull.toml").read_bytes()).hexdigest()
    assert data["config_sha256"] == expected_sha

    # Forced build
    assert build_task.main(["build", "--force", "--workspace", ws]) == 0
    capsys.readouterr()
    assert read_log(str(log)) == FOUR * 2

    # Changed source
    (sources / "t.csv").write_bytes(b"id\n1\n2\n")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert read_log(str(log)) == FOUR * 3

    # Changed config (comment appended)
    with open(w / "factpull.toml", "a", encoding="utf-8") as f:
        f.write("# a comment\n")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert read_log(str(log)) == FOUR * 4

    # Changed ledger
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "notes.txt").write_bytes(b"x")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert read_log(str(log)) == FOUR * 5

    # Further build: up to date again
    assert build_task.main(["build", "--workspace", ws]) == 0
    out = capsys.readouterr().out
    assert "Nothing changed since the last build" in out
    assert read_log(str(log)) == FOUR * 5