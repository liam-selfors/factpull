# hotdocs-criterion: sha256:bb24430cf7569b925130ec5a94de2d9c017170191927d7e13a6827c8a82d6109
import os
import stat
import sys

import pytest

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "log_path = " + repr(str(log_path)) + "\n"
        "args = sys.argv[1:]\n"
        "with open(log_path, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(' '.join(args) + '\\n')\n"
        "if args and args[0] == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    mode = os.stat(script).st_mode
    os.chmod(script, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_build_runs_dmt_steps_in_order(tmp_path, monkeypatch):
    duckdb = pytest.importorskip("duckdb")

    workspace = tmp_path / "w"
    workspace.mkdir()
    duckdb_path = tmp_path / "factpull.duckdb"
    toml_text = (
        "[output]\n"
        "duckdb_path = " + '"' + str(duckdb_path).replace("\\", "/") + '"' + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    sources = workspace / "sources"
    sources.mkdir()
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute('CREATE TABLE main."t" ("id" BIGINT)')
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(fake))
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    result = build_task.main(["build", "--workspace", str(workspace)])

    assert result == 0
    assert log_path.is_file()
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["compile", "plan", "apply --allow-destructive", "test"]