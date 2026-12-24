# hotdocs-criterion: sha256:862afd07b2511c48a7fc2c36f55e651e09675667d7c89e6ab83ae0f459be6496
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
    assert os.path.isfile(path), "real dmt not found at " + path
    assert os.access(path, os.X_OK), "real dmt at " + path + " is not executable"
    return path


def _make_workspace(tmp_path):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    (ws / "factpull.toml").write_text(
        "[sources]\n"
        + "paths = " + '["sources"]' + "\n"
        + "\n"
        + "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n",
        encoding="utf-8",
    )
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        + "1,Ada,ada@example.com\n"
        + "2,Bob,bob@example.com\n"
        + "3,Cy,cy@example.com\n",
        encoding="utf-8",
    )
    return ws


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    repo_root = _tool_root()
    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    built = capsys.readouterr()
    assert int(code or 0) == 0, "build failed:\n" + built.out + "\n" + built.err
    assert (ws / "factpull.duckdb").is_file()

    code = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(ws)],
        repo_root=repo_root,
    )
    out = capsys.readouterr()
    assert int(code or 0) == 0, "query failed: " + out.err
    lines = [line for line in out.out.split("\n") if line != ""]
    assert len(lines) >= 1
    assert lines[-1] == "3", out.out