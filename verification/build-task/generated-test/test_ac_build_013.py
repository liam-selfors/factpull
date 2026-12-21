# hotdocs-criterion: sha256:f44d0fda394536d11b2632d7e60327dad1f4430372cbd2429f78a4b5878efe8a
import hashlib
import json
import os
import stat
import sys

import duckdb

import build_task


COMMANDS = ["compile", "plan", "apply", "test"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _log_lines(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _assert_commands_times(log_path, times):
    lines = _log_lines(log_path)
    assert len(lines) == 4 * times, lines
    for cmd in COMMANDS:
        assert lines.count(cmd) == times, lines
    assert lines == COMMANDS * times


def test_ac_build_013_incremental_builds(tmp_path, monkeypatch, capsys):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    csv_path = w / "sources" / "t.csv"
    csv_path.write_bytes(b"id\n1\n")

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    toml_path = w / "factpull.toml"
    toml_path.write_text(toml_text, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    ws = str(w)
    rr = str(repo_root)

    # First build, then second build with nothing changed.
    capsys.readouterr()
    assert build_task.main(["build", "--workspace", ws], repo_root=rr) == 0
    capsys.readouterr()
    assert build_task.main(["build", "--workspace", ws], repo_root=rr) == 0
    out = capsys.readouterr().out
    assert out == "Nothing changed since the last build\n"
    _assert_commands_times(log_path, 1)

    build_json_path = w / ".factpull" / "build.json"
    assert build_json_path.is_file()
    build_json = json.loads(build_json_path.read_text(encoding="utf-8"))
    assert isinstance(build_json, dict)
    expected_sha = hashlib.sha256(toml_path.read_bytes()).hexdigest()
    assert build_json["config_sha256"] == expected_sha

    # --force rebuilds.
    assert build_task.main(["build", "--force", "--workspace", ws], repo_root=rr) == 0
    capsys.readouterr()
    _assert_commands_times(log_path, 2)

    # Changed source rebuilds.
    csv_path.write_bytes(b"id\n1\n2\n")
    assert build_task.main(["build", "--workspace", ws], repo_root=rr) == 0
    capsys.readouterr()
    _assert_commands_times(log_path, 3)

    # Changed config rebuilds.
    with open(toml_path, "a", encoding="utf-8") as fh:
        fh.write("# a comment\n")
    assert build_task.main(["build", "--workspace", ws], repo_root=rr) == 0
    capsys.readouterr()
    _assert_commands_times(log_path, 4)

    # Changed ledger rebuilds.
    ledger_dir = w / ".factpull" / "ledger"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    (ledger_dir / "notes.txt").write_text("x", encoding="utf-8")
    assert build_task.main(["build", "--workspace", ws], repo_root=rr) == 0
    capsys.readouterr()
    _assert_commands_times(log_path, 5)

    # And then it is up to date again.
    assert build_task.main(["build", "--workspace", ws], repo_root=rr) == 0
    out = capsys.readouterr().out
    assert "Nothing changed since the last build" in out
    _assert_commands_times(log_path, 5)