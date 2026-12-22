# hotdocs-criterion: sha256:102e9803acc5f047e244f6760e162a47df18685176452dfa9defbfb5202c7988
import os
import sys
from pathlib import Path

import build_task
import query_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + path
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    workspace = tmp_path / "ws"
    workspace.mkdir()
    sources = workspace / "sources"
    sources.mkdir()
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada,ada@example.com\n"
        "2,Bob,bob@example.com\n"
        "3,Cy,cy@example.com\n",
        encoding="utf-8",
    )
    (workspace / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + repr(str(workspace / "factpull.duckdb")).replace("'", "\"") + "\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(workspace)
    repo_root = _tool_root()

    rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    build_out = capsys.readouterr()
    assert int(rc or 0) == 0, "build failed:\nSTDOUT:\n" + build_out.out + "\nSTDERR:\n" + build_out.err
    assert (workspace / "factpull.duckdb").is_file()

    rc = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(workspace)],
        repo_root=repo_root,
    )
    out = capsys.readouterr()
    assert int(rc or 0) == 0, "query failed:\nSTDOUT:\n" + out.out + "\nSTDERR:\n" + out.err
    lines = [line for line in out.out.splitlines() if line != ""]
    assert lines, "query printed nothing"
    assert lines[-1] == "3", "unexpected query output: " + repr(out.out)