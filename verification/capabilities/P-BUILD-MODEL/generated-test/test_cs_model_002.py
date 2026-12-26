# hotdocs-criterion: sha256:1217ee45c0274f5d598242bc4aabc72575e325bdd2655f935456b0e906312fae
import os
import sys
from pathlib import Path

import pytest

import build_task
import factpull_cli


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("real dmt command not found at " + path)
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)

    toml_text = (
        "[sources]\n"
        + "paths = [" + '"sources"' + "]\n"
        + "\n"
        + "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    csv_text = (
        "customer_id,name,email\n"
        + "1,Ann Smith,ann@example.com\n"
        + "2,Bob Jones,bob@example.com\n"
        + "3,Cy Brown,cy@example.com\n"
    )
    (sources / "customers.csv").write_text(csv_text, encoding="utf-8")

    monkeypatch.chdir(workspace)
    tool_root = _tool_root()

    rc = factpull_cli.main(["build"], tool_root=tool_root)
    build_out = capsys.readouterr()
    assert rc == 0, "build failed:\nstdout:\n" + build_out.out + "\nstderr:\n" + build_out.err
    assert (workspace / "factpull.duckdb").is_file()

    rc = factpull_cli.main(["query", "select count(*) from customers"], tool_root=tool_root)
    out = capsys.readouterr()
    assert rc == 0, "query failed:\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    lines = [line for line in out.out.splitlines() if line.strip() != ""]
    assert lines, "query printed nothing"
    assert lines[-1].strip() == "3", "unexpected output: " + repr(out.out)