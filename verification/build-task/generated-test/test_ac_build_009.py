# hotdocs-criterion: sha256:981ad57aa8d49fde2d7142a03062c71ca70ad217ce554315fdf4305f25f21e7b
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
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(' '.join(args) + '\\n')\n"
        "if args and args[0] == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    mode = os.stat(script).st_mode
    os.chmod(script, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_build_runs_dmt_commands_in_order(tmp_path, monkeypatch):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    sources = w / "sources"
    sources.mkdir()
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    duckdb_path = w / "factpull.duckdb"
    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute("CREATE TABLE t (id BIGINT)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(dmt))

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["compile", "plan", "apply --allow-destructive", "test"]