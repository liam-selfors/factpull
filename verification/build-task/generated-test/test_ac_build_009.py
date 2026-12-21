# hotdocs-criterion: sha256:02283ee8f8ce0c451f730a6704cd6ba25b658d7f50158d68a62fc21d212c3a39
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
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(' '.join(sys.argv[1:]) + '\\n')\n"
        "if sys.argv[1:2] == ['test']:\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_build_runs_dmt_commands_in_order(tmp_path, monkeypatch):
    workspace = tmp_path / "w"
    workspace.mkdir()
    sources = workspace / "sources"
    sources.mkdir()
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = "[output]\nduckdb_path = " + repr(str(duckdb_path)) + "\n"
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute('CREATE TABLE main."t" ("id" BIGINT)')
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(fake))

    result = build_task.main(["build", "--workspace", str(workspace)])

    assert result == 0
    assert log_path.exists()
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["compile", "plan", "apply --allow-destructive", "test"]