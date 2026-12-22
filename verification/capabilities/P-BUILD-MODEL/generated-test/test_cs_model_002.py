# hotdocs-criterion: sha256:629ff5a6a44cd2f7e04f3112aace998541bcc76273938e47a13f761af5234f76
"""CS-MODEL-002: a workspace built from customers.csv holding 3 rows answers
"factpull query 'select count(*) from customers'" with 3."""

import os
import sys
from pathlib import Path

import build_task
import factpull_cli


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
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
        "2,Alan Turing,alan@example.com\n"
        "3,Grace Hopper,grace@example.com\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(workspace)
    tool_root = _tool_root()

    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=tool_root)
    built = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + built.out + "\nstderr:\n" + built.err
    assert (workspace / "factpull.duckdb").is_file()

    code = factpull_cli.main(
        ["query", "select count(*) from customers", "--workspace", str(workspace)],
        tool_root=tool_root,
    )
    out = capsys.readouterr()
    assert code == 0, "query failed:\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    lines = out.out.splitlines()
    assert lines, "query printed nothing"
    # Header line (column name) then the single value row.
    assert lines[-1] == "3"
    assert len(lines) == 2