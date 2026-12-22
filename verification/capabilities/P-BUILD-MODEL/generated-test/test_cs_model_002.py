# hotdocs-criterion: sha256:940fe87f998e2ebe8ba73ba065df01dc7d72d2fad21429908ffcd46a78d74e38
import os
import sys
from pathlib import Path

import build_task
import query_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    # The real dmt command: the file "dmt" in the folder of the running
    # Python interpreter, links not resolved. When missing, the test fails.
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + path
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    workspace = tmp_path / "ws"
    workspace.mkdir()
    sources = workspace / "sources"
    sources.mkdir()
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada,ada@example.com\n"
        "2,Bob,bob@example.com\n"
        "3,Cy,cy@example.com\n",
        encoding="utf-8",
    )
    (workspace / "factpull.toml").write_text(
        "[model]\n"
        "provider = " + '"none"' + "\n"
        "\n"
        "[output]\n"
        "target = " + '"duckdb"' + "\n"
        "duckdb_path = " + '"factpull.duckdb"' + "\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(workspace)

    repo_root = _tool_root()

    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    build_out = capsys.readouterr()
    assert code == 0, "build failed:\n" + build_out.out + "\n" + build_out.err
    assert (workspace / "factpull.duckdb").is_file()

    code = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(workspace)],
        repo_root=repo_root,
    )
    out = capsys.readouterr()
    assert (code or 0) == 0, out.err
    lines = out.out.splitlines()
    assert lines, "query printed nothing"
    assert lines[-1].strip() == "3", out.out
    assert "3" in [line.strip() for line in lines]