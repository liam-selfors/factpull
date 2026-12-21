# hotdocs-criterion: sha256:4922905b211cbf4ecbaa4a38701b598eb7fc1c1edfbf386c06a8e9f3293ce362
import hashlib
import json
import os
import stat
import sys
from collections import Counter

import duckdb

import build_task

COMMANDS = ["compile", "plan", "apply", "test"]
NOTHING = "Nothing changed since the last build"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line]


def assert_commands_times(log_path, n):
    lines = read_log(log_path)
    assert Counter(lines) == Counter({c: n for c in COMMANDS}), lines
    assert len(lines) == 4 * n
    for i in range(n):
        assert lines[4 * i:4 * i + 4] == COMMANDS, lines


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_ac_build_013_up_to_date_and_rebuild_triggers(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "t.csv"
    csv_path.write_bytes(b"id\n1\n")

    duckdb_path = tmp_path / "out.duckdb"
    toml_path = w / "factpull.toml"
    toml_text = (
        "[sources]\n"
        "paths = ['sources']\n"
        "\n"
        "[model]\n"
        "provider = 'none'\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    toml_path.write_text(toml_text, encoding="utf-8")

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = make_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    ws = str(w)

    # First build
    rc1 = build_task.main(["build", "--workspace", ws])
    out1 = capsys.readouterr().out
    assert rc1 == 0, out1
    assert_commands_times(log_path, 1)

    # Second build: up to date
    rc2 = build_task.main(["build", "--workspace", ws])
    out2 = capsys.readouterr().out
    assert rc2 == 0
    assert out2 == NOTHING + "\n"
    assert_commands_times(log_path, 1)

    build_json_path = w / ".factpull" / "build.json"
    assert build_json_path.is_file()
    data = json.loads(build_json_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert data["config_sha256"] == sha256_file(toml_path)

    # Forced build
    rc3 = build_task.main(["build", "--force", "--workspace", ws])
    capsys.readouterr()
    assert rc3 == 0
    assert_commands_times(log_path, 2)

    # Source content change
    csv_path.write_bytes(b"id\n1\n2\n")
    rc4 = build_task.main(["build", "--workspace", ws])
    out4 = capsys.readouterr().out
    assert rc4 == 0
    assert NOTHING not in out4
    assert_commands_times(log_path, 3)

    # Config change
    with open(toml_path, "a", encoding="utf-8") as f:
        f.write("# a comment\n")
    rc5 = build_task.main(["build", "--workspace", ws])
    out5 = capsys.readouterr().out
    assert rc5 == 0
    assert NOTHING not in out5
    assert_commands_times(log_path, 4)

    # Ledger change
    ledger_dir = w / ".factpull" / "ledger"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    (ledger_dir / "notes.txt").write_text("x", encoding="utf-8")
    rc6 = build_task.main(["build", "--workspace", ws])
    out6 = capsys.readouterr().out
    assert rc6 == 0
    assert NOTHING not in out6
    assert_commands_times(log_path, 5)

    # Further build: up to date again
    rc7 = build_task.main(["build", "--workspace", ws])
    out7 = capsys.readouterr().out
    assert rc7 == 0
    assert NOTHING in out7
    assert_commands_times(log_path, 5)