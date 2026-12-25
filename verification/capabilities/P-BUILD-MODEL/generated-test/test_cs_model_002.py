# hotdocs-criterion: sha256:6daa56bfb37195769e3104341188ffe0bf522454ebdf8fb14b7d5085c75b6b7e
import os
import sys

import build_task
import query_task


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt not found at " + path
    return path


def _make_workspace(tmp_path):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada,ada@example.com\n"
        "2,Bob,bob@example.com\n"
        "3,Cy,cy@example.com\n",
        encoding="utf-8",
    )
    toml = (
        "[sources]\n"
        "paths = [" + repr("sources") + "]\n"
        "\n"
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[output]\n"
        "target = " + repr("duckdb") + "\n"
        "duckdb_path = " + repr("factpull.duckdb") + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    return ws


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    ws = _make_workspace(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=str(repo_root))
    build_out = capsys.readouterr()
    assert code == 0, "build failed:\n" + build_out.out + "\n" + build_out.err
    assert os.path.isfile(str(ws / "factpull.duckdb"))

    code = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(ws)],
        repo_root=str(repo_root),
    )
    out = capsys.readouterr()
    assert code == 0, out.err
    lines = [line for line in out.out.split("\n") if line != ""]
    assert lines, "query printed nothing"
    assert lines[-1] == "3", out.out