# hotdocs-criterion: sha256:6825968ca1c5e7dff51687a9fa2f1853c6e26440ce88c12d2bf32a40a138a649
import hashlib
import json
import os
import stat
import sys

import duckdb

import build_task


FOUR = ["compile", "plan", "apply", "test"]


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _log_lines(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line != ""]


def _sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_ac_build_013_up_to_date_skip_and_rebuild_triggers(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    db_path = tmp_path / "out.duckdb"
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
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    con = duckdb.connect(str(db_path))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(dmt))

    ws = str(w)

    # First and second builds.
    rc1 = build_task.main(["build", "--workspace", ws])
    capsys.readouterr()
    assert rc1 == 0

    rc2 = build_task.main(["build", "--workspace", ws])
    out2 = capsys.readouterr().out
    assert rc2 == 0
    assert out2.strip() == "Nothing changed since the last build"
    assert out2 == "Nothing changed since the last build\n"
    assert _log_lines(log_path) == FOUR

    build_json = w / ".factpull" / "build.json"
    data = json.loads(build_json.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert data["config_sha256"] == _sha256_file(w / "factpull.toml")

    # Forced build.
    rc3 = build_task.main(["build", "--force", "--workspace", ws])
    capsys.readouterr()
    assert rc3 == 0
    assert _log_lines(log_path) == FOUR * 2

    # Changed source.
    (sources / "t.csv").write_text("id\n1\n2\n", encoding="utf-8")
    rc4 = build_task.main(["build", "--workspace", ws])
    capsys.readouterr()
    assert rc4 == 0
    assert _log_lines(log_path) == FOUR * 3

    # Changed config.
    with open(w / "factpull.toml", "a", encoding="utf-8") as f:
        f.write("# a comment\n")
    rc5 = build_task.main(["build", "--workspace", ws])
    capsys.readouterr()
    assert rc5 == 0
    assert _log_lines(log_path) == FOUR * 4

    # Changed ledger.
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "notes.txt").write_text("x", encoding="utf-8")
    rc6 = build_task.main(["build", "--workspace", ws])
    capsys.readouterr()
    assert rc6 == 0
    assert _log_lines(log_path) == FOUR * 5

    rc7 = build_task.main(["build", "--workspace", ws])
    out7 = capsys.readouterr().out
    assert rc7 == 0
    assert "Nothing changed since the last build" in out7
    assert _log_lines(log_path) == FOUR * 5