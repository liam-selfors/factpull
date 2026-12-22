# hotdocs-criterion: sha256:8ca48306159c2394e83cf96f84d3418a2ae83f23b4e04debbe05558ef30b1104
import os
import sys

import pytest

import factpull_cli


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + repr(path))
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (workspace / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n",
        encoding="utf-8",
    )
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Grace Hopper,grace@example.com\n"
        "3,Alan Turing,alan@example.com\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(workspace)

    build_code = factpull_cli.main(["build", "--workspace", str(workspace)])
    build_out = capsys.readouterr()
    assert build_code == 0, (
        "build failed: stdout=" + repr(build_out.out) + " stderr=" + repr(build_out.err)
    )
    assert (workspace / "factpull.duckdb").is_file()

    query_code = factpull_cli.main(
        ["query", "select count(*) from customers", "--workspace", str(workspace)]
    )
    out = capsys.readouterr()
    assert query_code == 0, "query failed: stderr=" + repr(out.err)

    lines = [line for line in out.out.split("\n") if line.strip() != ""]
    assert lines, "query printed nothing"
    assert lines[-1].strip() == "3", "query output: " + repr(out.out)