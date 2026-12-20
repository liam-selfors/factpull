# hotdocs-criterion: sha256:cf20c5bba24a4749629ff52cccc370f75cd29e5a30a392ff8460184e16d7404a
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script_path = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write(' '.join(sys.argv[1:]) + '\\n')\n"
        + "if sys.argv[1:2] == ['test']:\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def test_ac_build_009_dmt_commands_run_in_order_with_arguments(tmp_path, monkeypatch):
    w = tmp_path / "w"
    w.mkdir()
    duckdb_path = tmp_path / "factpull.duckdb"
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + repr(str(duckdb_path)).replace("'", '"') + "\n",
        encoding="utf-8",
    )
    sources = w / "sources"
    sources.mkdir()
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute('CREATE TABLE main."t" ("id" BIGINT)')
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake_dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(fake_dmt))

    result = build_task.main(["build", "--workspace", str(w)])

    assert result == 0
    assert log_path.is_file()
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["compile", "plan", "apply --allow-destructive", "test"]