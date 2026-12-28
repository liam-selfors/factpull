# hotdocs-criterion: sha256:2e9cb4423551957b4b1f0b6dc3df17652f7663dc9660b5a47a709ea8af21a26a
import os
import sys
from pathlib import Path

import build_task
import query_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    # The file "dmt" in the folder of the running interpreter, links not resolved.
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
    assert os.access(path, os.X_OK), "real dmt command at " + repr(path) + " is not executable"
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    ws.mkdir()
    sources = ws / "sources"
    sources.mkdir()
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Grace Hopper,grace@example.com\n"
        "3,Alan Turing,alan@example.com\n",
        encoding="utf-8",
    )
    db_path = str(ws / "factpull.duckdb")
    toml = (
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
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    monkeypatch.chdir(ws)
    repo_root = _tool_root()

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    built = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + repr(built.out) + " stderr=" + repr(built.err)
    assert os.path.isfile(db_path)

    code = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(ws)],
        repo_root=repo_root,
    )
    out = capsys.readouterr()
    assert code == 0, "query failed: stdout=" + repr(out.out) + " stderr=" + repr(out.err)
    lines = out.out.splitlines()
    # A header line, then the one row holding the count.
    assert len(lines) == 2, repr(out.out)
    assert lines[-1] == "3", repr(out.out)