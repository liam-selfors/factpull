# hotdocs-criterion: sha256:4ce6c83eb8958a3469f53c11790341321b8e9fc29c6203cabf5685e06864bf24
import os
import sys

import build_task
import query_task


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
    return path


def _make_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "sources").mkdir()
    toml_text = (
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")
    csv_text = (
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Grace Hopper,grace@example.com\n"
        "3,Alan Turing,alan@example.com\n"
    )
    (ws / "sources" / "customers.csv").write_text(csv_text, encoding="utf-8")
    return ws


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(ws)

    # Given: a workspace that "factpull build" has built from customers.csv
    build_code = build_task.main(["build", "--workspace", str(ws)])
    build_out = capsys.readouterr()
    assert int(build_code or 0) == 0, (
        "build failed: stdout=" + repr(build_out.out) + " stderr=" + repr(build_out.err)
    )
    assert (ws / "factpull.duckdb").is_file()

    # When: "factpull query 'select count(*) from customers'" runs
    code = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(ws)]
    )
    out = capsys.readouterr()

    # Then: it prints 3
    assert int(code or 0) == 0, "query failed: stderr=" + repr(out.err)
    lines = [line for line in out.out.splitlines() if line.strip() != ""]
    assert lines, "query printed nothing"
    assert lines[-1].strip() == "3", "unexpected query output: " + repr(out.out)