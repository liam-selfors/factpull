# hotdocs-criterion: sha256:b778028c6c70d0e6a3dcbe95f51b377024947d4d64bb0e37b4e86e26859a7e88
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
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
    assert os.access(path, os.X_OK), "real dmt command is not executable: " + repr(path)
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    config = (
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(config, encoding="utf-8")
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ann Smith,ann@example.com\n"
        "2,Bob Jones,bob@example.com\n"
        "3,Cy Brown,cy@example.com\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(ws)

    root = tool_root()
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=root)
    build_out = capsys.readouterr()
    assert code == 0, "build failed:\nSTDOUT:\n" + build_out.out + "\nSTDERR:\n" + build_out.err
    assert (ws / "factpull.duckdb").is_file()

    code = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(ws)],
        repo_root=root,
    )
    out = capsys.readouterr()
    assert code == 0, "query failed: " + out.err
    lines = [line for line in out.out.split("\n") if line.strip() != ""]
    assert lines, "query printed nothing"
    assert lines[-1].strip() == "3", "unexpected query output: " + repr(out.out)