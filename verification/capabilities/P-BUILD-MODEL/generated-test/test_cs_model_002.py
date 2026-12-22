# hotdocs-criterion: sha256:4e44b7b60f04be4240ab6a0c86f79e9d17a4fd543ef4cdde34674a07a859374d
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
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "sources").mkdir()
    toml = (
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")
    csv_text = (
        "customer_id,name,email\n"
        + "1,Ada Lovelace,ada@example.com\n"
        + "2,Alan Turing,alan@example.com\n"
        + "3,Grace Hopper,grace@example.com\n"
    )
    (workspace / "sources" / "customers.csv").write_text(csv_text, encoding="utf-8")

    monkeypatch.chdir(workspace)
    repo_root = _tool_root()

    rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    built = capsys.readouterr()
    assert rc == 0, "build failed: stdout=" + repr(built.out) + " stderr=" + repr(built.err)
    assert (workspace / "factpull.duckdb").is_file()

    rc = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(workspace)],
        repo_root=repo_root,
    )
    out = capsys.readouterr()
    assert rc == 0, "query failed: stderr=" + repr(out.err)
    lines = out.out.splitlines()
    assert len(lines) == 2, repr(out.out)
    assert lines[-1] == "3", repr(out.out)