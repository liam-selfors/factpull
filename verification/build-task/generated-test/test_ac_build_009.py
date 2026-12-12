# hotdocs-criterion: sha256:2ce4aea06e7634082504a8beffcd16345f3e8b619eebecef43517cc97dc19de7
import json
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
    mode = os.stat(script).st_mode
    os.chmod(script, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_009_runs_dmt_commands_in_order(tmp_path, monkeypatch):
    workspace = tmp_path / "w"
    workspace.mkdir()
    duckdb_path = tmp_path / "w.duckdb"

    toml_text = "[output]\n" + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    sources = workspace / "sources"
    sources.mkdir()
    (sources / "t.csv").write_bytes(b"id\n1\n")

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute('CREATE TABLE main."t" ("id" BIGINT)')
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake_dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(fake_dmt))

    rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=str(tmp_path))

    assert rc == 0
    assert log_path.is_file()
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["compile", "plan", "apply --allow-destructive", "test"]