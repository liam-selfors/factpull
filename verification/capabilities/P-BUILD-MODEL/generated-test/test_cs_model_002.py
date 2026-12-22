# hotdocs-criterion: sha256:0b1d06ceb74b1a22409876ec3c7f2f2902456b873197f2c9a0b971ac61464d40
import os
import sys
from pathlib import Path

import build_task
import query_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    return os.path.join(os.path.dirname(sys.executable), "dmt")


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    assert os.path.isfile(dmt), "real dmt not found at " + repr(dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    toml_text = (
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Alan Turing,alan@example.com\n"
        "3,Grace Hopper,grace@example.com\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(ws)

    repo_root = _tool_root()

    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    built = capsys.readouterr()
    assert (rc or 0) == 0, "build failed:\nstdout:\n" + built.out + "\nstderr:\n" + built.err
    assert (ws / "factpull.duckdb").is_file()

    rc = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(ws)],
        repo_root=repo_root,
    )
    out = capsys.readouterr()
    assert (rc or 0) == 0, "query failed: " + out.err
    lines = [line for line in out.out.split("\n") if line != ""]
    assert len(lines) == 2, out.out
    assert lines[-1] == "3", out.out