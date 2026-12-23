# hotdocs-criterion: sha256:227617ca8cef03270ad65a9238bf234b54fee47f29c55c0ed8b75f04d8931645
import os
import sys
from pathlib import Path

import build_task
import query_task


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing at " + path
    assert os.access(path, os.X_OK), "the real dmt command is not executable at " + path
    return path


def make_workspace(tmp_path):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    toml = (
        "[model]\n"
        "provider = " + '"none"' + "\n"
        "\n"
        "[output]\n"
        "target = " + '"duckdb"' + "\n"
        "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    csv_text = (
        "customer_id,name,email\n"
        "1,Ada,ada@example.com\n"
        "2,Bob,bob@example.com\n"
        "3,Cy,cy@example.com\n"
    )
    (ws / "sources" / "customers.csv").write_text(csv_text, encoding="utf-8")
    return ws


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    root = tool_root()
    ws = make_workspace(tmp_path)
    monkeypatch.chdir(str(ws))

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=root)
    built = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + built.out + "\nstderr:\n" + built.err
    assert (ws / "factpull.duckdb").is_file()

    code = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(ws)],
        repo_root=root,
    )
    out = capsys.readouterr()
    assert code == 0, "query failed:\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    lines = [line for line in out.out.split("\n") if line != ""]
    assert len(lines) >= 1
    assert lines[-1] == "3", out.out