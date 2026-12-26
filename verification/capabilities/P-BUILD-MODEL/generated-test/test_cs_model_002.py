# hotdocs-criterion: sha256:802146833c1804e59487b9c06ed560907c5d40b6d6f445e6550532427a0984da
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

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Alice,alice@example.com\n"
        "2,Bob,bob@example.com\n"
        "3,Carol,carol@example.com\n",
        encoding="utf-8",
    )
    duckdb_path = str(workspace / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + '"' + duckdb_path.replace("\\", "\\\\").replace('"', '\\"') + '"' + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    monkeypatch.chdir(workspace)
    repo_root = _tool_root()

    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    built = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + built.out + "\nstderr:\n" + built.err
    assert os.path.isfile(duckdb_path)

    code = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(workspace)],
        repo_root=repo_root,
    )
    out = capsys.readouterr()
    assert code == 0, "query failed:\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    lines = [line for line in out.out.split("\n") if line != ""]
    assert lines, "query printed nothing"
    assert lines[-1] == "3"