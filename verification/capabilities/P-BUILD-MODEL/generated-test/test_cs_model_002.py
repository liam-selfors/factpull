# hotdocs-criterion: sha256:d9ab4bc067d32952021f0443bb38a56162ee70ce73eae401baf11c87db425086
import json
import os
import stat
import sys

import duckdb

import build_task
import query_task


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script_path = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path


def test_cs_model_002_query_counts_built_customers(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    duckdb_path = tmp_path / "factpull.duckdb"
    config_text = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(config_text, encoding="utf-8")

    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Grace Hopper,grace@example.com\n"
        "3,Alan Turing,alan@example.com\n",
        encoding="utf-8",
    )

    # A fake dmt creates no table, so the test creates the expected table
    # itself. Extra nullable columns cover a possible surrogate key; VARCHAR
    # columns accept every loaded cell.
    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute(
            'CREATE TABLE main."customers" ('
            '"customers_key" VARCHAR, "customer_id" VARCHAR, '
            '"name" VARCHAR, "email" VARCHAR)'
        )
    finally:
        con.close()

    script_path, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script_path))
    monkeypatch.chdir(workspace)

    rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=str(repo_root))
    build_out = capsys.readouterr()
    assert rc == 0, build_out.out + build_out.err
    assert log_path.is_file()
    assert "test" in log_path.read_text(encoding="utf-8").split()

    rc = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(workspace)],
        repo_root=str(repo_root),
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    lines = [line for line in out.out.split("\n") if line != ""]
    assert lines, out.out
    assert lines[-1] == "3", out.out