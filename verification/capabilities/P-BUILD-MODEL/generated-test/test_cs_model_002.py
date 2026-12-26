# hotdocs-criterion: sha256:e76396e860b1c060519ba1d266bbbfecdcd8d0d5718771e01116b3352c20720c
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
    assert os.access(path, os.X_OK), "real dmt command is not executable: " + path
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    root = _tool_root()

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    db_path = str(ws / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + repr(db_path).replace("'", '"') + "\n"
    )
    # repr may produce single quotes; TOML basic strings need double quotes.
    # A tmp path holds no double quote or backslash on macOS/Linux.
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada,ada@example.com\n"
        "2,Bob,bob@example.com\n"
        "3,Cy,cy@example.com\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(ws)

    code = build_task.main(["build"], repo_root=root)
    built = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + built.out + " stderr=" + built.err
    assert os.path.isfile(db_path)

    code = query_task.main(["query", "select count(*) from customers"], repo_root=root)
    out = capsys.readouterr()
    assert code == 0, "query failed: stderr=" + out.err
    lines = out.out.splitlines()
    assert len(lines) >= 1
    assert lines[-1] == "3", "query printed: " + repr(out.out)