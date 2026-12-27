# hotdocs-criterion: sha256:5dc1b0129a41f88eeeb33a8eece46aa2625ed0cd28ed8762bbc7f25759413b73
"""CS-MODEL-002: a workspace built from customers.csv with 3 rows answers
"select count(*) from customers" with 3, using the real dmt."""

import os
import sys
from pathlib import Path

import build_task
import query_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    # The real dmt: the file "dmt" in the folder of the running interpreter,
    # links not resolved. When missing the test fails; it is never skipped.
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt not found at " + repr(path)
    assert os.access(path, os.X_OK), "real dmt at " + repr(path) + " is not executable"
    return path


def _make_workspace(tmp_path):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    duckdb_path = str(ws / "factpull.duckdb")
    toml = (
        "[sources]\n"
        + "paths = [" + '"sources"' + "]\n"
        + "\n"
        + "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"' + duckdb_path.replace("\\", "\\\\").replace('"', '\\"') + '"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    csv_text = (
        "customer_id,name,email\n"
        + "1,Ada,ada@example.com\n"
        + "2,Bob,bob@example.com\n"
        + "3,Cy,cy@example.com\n"
    )
    (sources / "customers.csv").write_text(csv_text, encoding="utf-8")
    return ws, duckdb_path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    root = _tool_root()
    ws, duckdb_path = _make_workspace(tmp_path)
    monkeypatch.chdir(str(ws))

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=root)
    built = capsys.readouterr()
    assert int(code or 0) == 0, (
        "factpull build failed\nstdout:\n" + built.out + "\nstderr:\n" + built.err
    )
    assert os.path.isfile(duckdb_path), "no database after build at " + repr(duckdb_path)

    code = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(ws)],
        repo_root=root,
    )
    out = capsys.readouterr()
    assert int(code or 0) == 0, (
        "factpull query failed\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    )
    lines = out.out.splitlines()
    # A header line with the column name, then the one row's value.
    assert len(lines) == 2, "unexpected query output: " + repr(out.out)
    assert lines[1] == "3", "expected 3, got: " + repr(out.out)