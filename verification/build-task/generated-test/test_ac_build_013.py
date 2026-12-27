# hotdocs-criterion: sha256:a695da0b9bbd5982d35760855529b8b9f589f3b5cc78fa376954233a768e2879
"""AC-BUILD-013: a build stops at step 2a when the workspace is up to date,
and runs in full with --force, after a source change, after a config change,
and after a ledger change."""

import hashlib
import json
import os
import stat
import sys

import duckdb

import build_task


NOTHING = "Nothing changed since the last build"
FOUR = ["compile", "plan", "apply", "test"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        "                    path = path[1:-1]\n"
        "                break\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line]


def _sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_ac_build_013_up_to_date_and_rebuild_triggers(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "t.csv"
    csv_path.write_bytes(b"id\n1\n")

    duckdb_path = tmp_path / "factpull.duckdb"
    config_path = w / "factpull.toml"
    config_path.write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    repo_root = str(tmp_path)
    ws = str(w)

    # First build: runs in full.
    rc1 = build_task.main(["build", "--workspace", ws], repo_root=repo_root)
    captured1 = capsys.readouterr()
    assert rc1 == 0, captured1.err

    # Second build: up to date.
    rc2 = build_task.main(["build", "--workspace", ws], repo_root=repo_root)
    captured2 = capsys.readouterr()
    assert rc2 == 0, captured2.err
    assert captured2.out == NOTHING + "\n"
    assert _log(log_path) == FOUR

    build_json_path = w / ".factpull" / "build.json"
    assert build_json_path.is_file()
    build_json = json.loads(build_json_path.read_text(encoding="utf-8"))
    assert isinstance(build_json, dict)
    assert build_json["config_sha256"] == _sha256_file(config_path)

    # --force runs in full.
    rc3 = build_task.main(["build", "--force", "--workspace", ws], repo_root=repo_root)
    captured3 = capsys.readouterr()
    assert rc3 == 0, captured3.err
    assert _log(log_path) == FOUR * 2

    # A changed source runs in full.
    csv_path.write_bytes(b"id\n1\n2\n")
    rc4 = build_task.main(["build", "--workspace", ws], repo_root=repo_root)
    captured4 = capsys.readouterr()
    assert rc4 == 0, captured4.err
    assert _log(log_path) == FOUR * 3

    # A changed factpull.toml runs in full.
    with open(config_path, "a", encoding="utf-8") as f:
        f.write("# a comment\n")
    rc5 = build_task.main(["build", "--workspace", ws], repo_root=repo_root)
    captured5 = capsys.readouterr()
    assert rc5 == 0, captured5.err
    assert _log(log_path) == FOUR * 4

    # A changed ledger folder runs in full.
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "notes.txt").write_bytes(b"x")
    rc6 = build_task.main(["build", "--workspace", ws], repo_root=repo_root)
    captured6 = capsys.readouterr()
    assert rc6 == 0, captured6.err
    assert _log(log_path) == FOUR * 5

    # And then it is up to date again.
    rc7 = build_task.main(["build", "--workspace", ws], repo_root=repo_root)
    captured7 = capsys.readouterr()
    assert rc7 == 0, captured7.err
    assert NOTHING in captured7.out
    assert _log(log_path) == FOUR * 5