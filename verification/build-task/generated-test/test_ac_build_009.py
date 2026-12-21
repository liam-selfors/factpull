# hotdocs-criterion: sha256:61d76aa895885502ba01fde373e02c154125ae55780ef34e0be79e0c60e6318b
import os
import stat
import sys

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


def test_ac_build_009_dmt_called_with_documented_arguments(tmp_path, monkeypatch):
    import duckdb

    w = tmp_path / "w"
    w.mkdir()
    duckdb_path = tmp_path / "factpull.duckdb"
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )
    sources = w / "sources"
    sources.mkdir()
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute('CREATE TABLE "main"."t" ("id" BIGINT)')
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(script))
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    result = build_task.main(["build", "--workspace", str(w)])

    assert result == 0
    assert log_path.exists()
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["compile", "plan", "apply --allow-destructive", "test"]