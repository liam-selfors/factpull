# hotdocs-criterion: sha256:6222900eb24970110335b10ae126c53c09e2bbf15e79fdafcb0d1a2cbd7560c7
"""CS-MODEL-002: a workspace built from customers.csv with 3 rows answers
"factpull query 'select count(*) from customers'" with 3."""

import os
import sys

import factpull_cli


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing at " + path
    assert os.access(path, os.X_OK), "the real dmt command is not executable: " + path
    return path


def _write_workspace(ws):
    os.makedirs(os.path.join(ws, "sources"))
    toml = (
        "[model]\n"
        "provider = " + '"none"' + "\n"
        "\n"
        "[output]\n"
        "target = " + '"duckdb"' + "\n"
        "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    with open(os.path.join(ws, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write(toml)
    csv_text = (
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Grace Hopper,grace@example.com\n"
        "3,Alan Turing,alan@example.com\n"
    )
    with open(os.path.join(ws, "sources", "customers.csv"), "w", encoding="utf-8", newline="") as f:
        f.write(csv_text)


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = str(tmp_path / "ws")
    _write_workspace(ws)
    monkeypatch.chdir(ws)

    build_code = factpull_cli.main(["build"])
    build_out = capsys.readouterr()
    assert int(build_code or 0) == 0, (
        "factpull build failed\nstdout:\n" + build_out.out + "\nstderr:\n" + build_out.err
    )
    assert os.path.isfile(os.path.join(ws, "factpull.duckdb"))

    query_code = factpull_cli.main(["query", "select count(*) from customers"])
    query_out = capsys.readouterr()
    assert int(query_code or 0) == 0, (
        "factpull query failed\nstdout:\n" + query_out.out + "\nstderr:\n" + query_out.err
    )

    lines = [line for line in query_out.out.split("\n") if line.strip() != ""]
    assert lines, "factpull query printed nothing"
    assert lines[-1].strip() == "3", "expected the count 3, got:\n" + query_out.out
    assert "3" in [line.strip() for line in lines]