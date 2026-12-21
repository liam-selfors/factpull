# hotdocs-criterion: sha256:61521cb3da9c74f72384699e18fc4c987d0e6b92adc8b07c069bba0117a6d8ff
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(' '.join(args) + '\\n')\n"
        "if args and args[0] == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    mode = os.stat(script).st_mode
    os.chmod(script, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_009_build_runs_dmt_commands_in_order(tmp_path, monkeypatch):
    w = tmp_path / "w"
    w.mkdir()
    # factpull.toml with every key at its default; duckdb_path defaults to
    # <workspace>/factpull.duckdb, which is inside tmp_path.
    (w / "factpull.toml").write_text("", encoding="utf-8")
    sources = w / "sources"
    sources.mkdir()
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    db_path = w / "factpull.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        con.execute('CREATE TABLE "main"."t" ("id" BIGINT)')
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    assert log_path.exists()
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["compile", "plan", "apply --allow-destructive", "test"]