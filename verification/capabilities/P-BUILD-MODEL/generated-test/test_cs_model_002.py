# hotdocs-criterion: sha256:30cd7ba20e6bad93253776d266e84274ae47143d5a3a3e4d5594e368dfe04e72
import os
import sys

import factpull_cli


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing at " + path
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    workspace = tmp_path / "ws"
    workspace.mkdir()
    sources = workspace / "sources"
    sources.mkdir()
    (workspace / "factpull.toml").write_text(
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n",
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

    build_code = factpull_cli.main(["build"])
    build_out = capsys.readouterr()
    assert build_code == 0, (
        "factpull build failed:\nstdout:\n" + build_out.out + "\nstderr:\n" + build_out.err
    )
    assert (workspace / "factpull.duckdb").is_file()

    query_code = factpull_cli.main(["query", "select count(*) from customers"])
    query_out = capsys.readouterr()
    assert query_code == 0, (
        "factpull query failed:\nstdout:\n" + query_out.out + "\nstderr:\n" + query_out.err
    )

    lines = query_out.out.splitlines()
    assert lines, "factpull query printed nothing"
    assert lines[-1] == "3", "expected the count 3, got:\n" + query_out.out
    assert "3" in lines