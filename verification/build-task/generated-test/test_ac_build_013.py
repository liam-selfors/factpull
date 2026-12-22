# hotdocs-criterion: sha256:9b473ec68874ff314fdac7ffdc6012c50fd374b27903bc20f116aeef3146b2fb
import hashlib
import json
import os
import stat
import sys

import duckdb

import build_task


COMMANDS = ["compile", "plan", "apply", "test"]
NOTHING = "Nothing changed since the last build"


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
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
        "                break\n"
        "    if path:\n"
        "        if not os.path.isabs(path):\n"
        "            path = os.path.join(os.getcwd(), path)\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_ac_build_013_up_to_date_and_rebuild_triggers(tmp_path, monkeypatch, capsys):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "t.csv"
    csv_path.write_text("id\n1\n", encoding="utf-8")

    duckdb_path = tmp_path / "out.duckdb"
    toml_path = ws / "factpull.toml"
    toml_path.write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    w = str(ws)

    # First build, then a second that finds nothing changed.
    capsys.readouterr()
    assert build_task.main(["build", "--workspace", w]) == 0
    first = capsys.readouterr()
    assert build_task.main(["build", "--workspace", w]) == 0
    second = capsys.readouterr()
    assert second.out.splitlines() == [NOTHING], (first, second)
    assert _log(log_path) == COMMANDS

    build_json = ws / ".factpull" / "build.json"
    assert build_json.is_file()
    data = json.loads(build_json.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert data["config_sha256"] == _sha256_file(toml_path)

    # --force runs the build in full.
    assert build_task.main(["build", "--force", "--workspace", w]) == 0
    capsys.readouterr()
    assert _log(log_path) == COMMANDS * 2

    # A changed source runs the build in full.
    csv_path.write_text("id\n1\n2\n", encoding="utf-8")
    assert build_task.main(["build", "--workspace", w]) == 0
    capsys.readouterr()
    assert _log(log_path) == COMMANDS * 3

    # A changed factpull.toml runs the build in full.
    with open(toml_path, "a", encoding="utf-8") as f:
        f.write("# a comment\n")
    assert build_task.main(["build", "--workspace", w]) == 0
    capsys.readouterr()
    assert _log(log_path) == COMMANDS * 4

    # A new ledger file runs the build in full.
    ledger = ws / ".factpull" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "notes.txt").write_text("x", encoding="utf-8")
    assert build_task.main(["build", "--workspace", w]) == 0
    capsys.readouterr()
    assert _log(log_path) == COMMANDS * 5

    # And then nothing has changed again.
    assert build_task.main(["build", "--workspace", w]) == 0
    last = capsys.readouterr()
    assert NOTHING in last.out
    assert _log(log_path) == COMMANDS * 5