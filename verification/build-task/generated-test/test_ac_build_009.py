# hotdocs-criterion: sha256:1070e73abe35fbe26ea68632849cc3b90cbbc901854326f1bace7a793710d718
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script_path = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "args = sys.argv[1:]\n"
        + "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write(' '.join(args) + '\\n')\n"
        + "if args and args[0] == 'test':\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(str(script_path)).st_mode
    os.chmod(str(script_path), mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def test_build_runs_dmt_commands_in_order(tmp_path, monkeypatch):
    workspace = tmp_path / "w"
    workspace.mkdir()
    duckdb_path = tmp_path / "factpull.duckdb"
    toml_text = "[output]\n" + "duckdb_path = " + repr(str(duckdb_path)).replace("'", '"') + "\n"
    # Use a TOML literal string to avoid escaping issues with backslashes.
    toml_text = "[output]\n" + "duckdb_path = '" + str(duckdb_path) + "'\n"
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
    script_path = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script_path))

    result = build_task.main(["build", "--workspace", str(workspace)])

    assert result == 0
    assert log_path.is_file()
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["compile", "plan", "apply --allow-destructive", "test"]