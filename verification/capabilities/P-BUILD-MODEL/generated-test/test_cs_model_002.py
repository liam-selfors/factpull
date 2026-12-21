# hotdocs-criterion: sha256:fe9c434c622fa19df17c4ad31f18721531e7cda8009078ab3d0951ed661e2070
import os
import stat
import sys

import duckdb

import build_task
import query_task


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script_path = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "log_path = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log_path, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('PASS not_null__customers')\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0errored".replace("0errored", "0 errored")) + ")\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Grace Hopper,grace@example.com\n"
        "3,Alan Turing,alan@example.com\n",
        encoding="utf-8",
    )

    db_path = tmp_path / "factpull.duckdb"
    project_dir = workspace / "model"
    toml_text = (
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[output]\n"
        "project_dir = " + repr(str(project_dir)) + "\n"
        "target = " + repr("duckdb") + "\n"
        "duckdb_path = " + repr(str(db_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # The fake dmt creates no table, so create the expected table up front.
    # Every column is VARCHAR and nullable so that the loader's COPY works
    # whether or not the model gives customers a surrogate key.
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            'CREATE TABLE main."customers" ('
            '"customers_key" VARCHAR, '
            '"customer_id" VARCHAR, '
            '"name" VARCHAR, '
            '"email" VARCHAR)'
        )
    finally:
        con.close()

    script_path, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script_path))
    monkeypatch.chdir(tmp_path)

    rc = build_task.main(
        ["build", "--workspace", str(workspace)], repo_root=str(repo_root)
    )
    build_out = capsys.readouterr()
    assert rc == 0, (build_out.out, build_out.err)
    assert log_path.is_file()
    logged = log_path.read_text(encoding="utf-8").split()
    assert "apply" in logged and "test" in logged

    rc = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(workspace)],
        repo_root=str(repo_root),
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    lines = [line for line in out.out.split("\n") if line != ""]
    assert lines, out.out
    assert lines[-1] == "3", out.out