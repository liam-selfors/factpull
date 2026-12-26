# hotdocs-criterion: sha256:ae4c1e84ab553a4c4adf0aaf20cc72ad349d83729e96143c074832ade87e61ab
"""CS-MODEL-002: a workspace built from customers.csv with 3 rows answers
"select count(*) from customers" with 3, using the real dmt command."""

import os
import sys

import build_task
import query_task


def real_dmt_path():
    # The file "dmt" in the folder of the running Python interpreter,
    # links not resolved.
    return os.path.join(os.path.dirname(sys.executable), "dmt")


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = real_dmt_path()
    # When the real dmt is missing the test fails; it is not skipped and
    # no fake dmt is written.
    assert os.path.isfile(dmt), "real dmt command not found at " + repr(dmt)
    assert os.access(dmt, os.X_OK), "real dmt command is not executable: " + repr(dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    # A fresh repo_root with no gen/ folder, so every dependency is the
    # tool's own copy.
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        + "1,Ann,ann@example.com\n"
        + "2,Bob,bob@example.com\n"
        + "3,Cy,cy@example.com\n",
        encoding="utf-8",
    )
    (workspace / "factpull.toml").write_text(
        "[sources]\n"
        + 'paths = ["sources"]\n'
        + "\n"
        + "[model]\n"
        + 'provider = "none"\n'
        + "\n"
        + "[output]\n"
        + 'target = "duckdb"\n'
        + 'duckdb_path = "factpull.duckdb"\n',
        encoding="utf-8",
    )

    monkeypatch.chdir(workspace)

    build_code = build_task.main(["build"], repo_root=str(repo_root))
    built = capsys.readouterr()
    assert int(build_code or 0) == 0, (
        "factpull build failed: exit "
        + repr(build_code)
        + "\nstdout:\n"
        + built.out
        + "\nstderr:\n"
        + built.err
    )
    assert os.path.isfile(workspace / "factpull.duckdb")

    query_code = query_task.main(
        ["query", "select count(*) from customers"], repo_root=str(repo_root)
    )
    queried = capsys.readouterr()
    assert int(query_code or 0) == 0, (
        "factpull query failed: exit " + repr(query_code) + "\nstderr:\n" + queried.err
    )

    lines = queried.out.splitlines()
    # A header line with the column name, then the one row holding the count.
    assert len(lines) == 2, repr(queried.out)
    assert lines[-1] == "3", repr(queried.out)