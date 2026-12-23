# hotdocs-criterion: sha256:89f648d4fdf88d7d2fdb1892cad9cb11fcfb284c7adf0d75ad22de40605013b7
import hashlib
import json
import os
import stat
import sys

import duckdb

import build_task


NOTHING = "Nothing changed since the last build"
FOUR = ["compile", "plan", "apply", "test"]


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = ""
    src += "#!" + sys.executable + "\n"
    src += "import os\n"
    src += "import shutil\n"
    src += "import sys\n"
    src += "LOG = " + repr(str(log_path)) + "\n"
    src += "TEMPLATE = " + repr(str(template_path)) + "\n"
    src += "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    src += "with open(LOG, 'a', encoding='utf-8') as f:\n"
    src += "    f.write(cmd + '\\n')\n"
    src += "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
    src += "    target = None\n"
    src += "    with open('profiles.yml', encoding='utf-8') as f:\n"
    src += "        for line in f:\n"
    src += "            s = line.strip()\n"
    src += "            if s.startswith('path:'):\n"
    src += "                target = s[len('path:'):].strip()\n"
    src += "                if len(target) >= 2 and target[0] == target[-1] and target[0] in '\\'\"':\n"
    src += "                    target = target[1:-1]\n"
    src += "                break\n"
    src += "    if target:\n"
    src += "        shutil.copyfile(TEMPLATE, target)\n"
    src += "if cmd == 'test':\n"
    src += "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    src += "sys.exit(0)\n"
    script.write_text(src, encoding="utf-8")
    os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _log_lines(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_ac_build_013(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_bytes(b"id\n1\n")

    duckdb_path = tmp_path / "out.duckdb"
    toml = ""
    toml += "[sources]\n"
    toml += "paths = [\"sources\"]\n"
    toml += "\n"
    toml += "[model]\n"
    toml += "provider = \"none\"\n"
    toml += "\n"
    toml += "[output]\n"
    toml += "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    ws = str(w)

    # First build runs in full.
    capsys.readouterr()
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert _log_lines(log_path) == FOUR

    # Second build is up to date.
    assert build_task.main(["build", "--workspace", ws]) == 0
    out = capsys.readouterr().out
    assert out == NOTHING + "\n"
    assert _log_lines(log_path) == FOUR

    build_json = json.loads((w / ".factpull" / "build.json").read_text(encoding="utf-8"))
    assert isinstance(build_json, dict)
    expected_sha = hashlib.sha256((w / "factpull.toml").read_bytes()).hexdigest()
    assert build_json["config_sha256"] == expected_sha

    # --force runs again.
    assert build_task.main(["build", "--force", "--workspace", ws]) == 0
    capsys.readouterr()
    assert _log_lines(log_path) == FOUR * 2

    # A changed source runs again.
    (w / "sources" / "t.csv").write_bytes(b"id\n1\n2\n")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert _log_lines(log_path) == FOUR * 3

    # A changed config runs again.
    with open(w / "factpull.toml", "a", encoding="utf-8") as f:
        f.write("# a comment\n")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert _log_lines(log_path) == FOUR * 4

    # A changed ledger runs again.
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "notes.txt").write_text("x", encoding="utf-8")
    assert build_task.main(["build", "--workspace", ws]) == 0
    capsys.readouterr()
    assert _log_lines(log_path) == FOUR * 5

    # And then it is up to date again.
    assert build_task.main(["build", "--workspace", ws]) == 0
    out = capsys.readouterr().out
    assert out == NOTHING + "\n"
    assert _log_lines(log_path) == FOUR * 5