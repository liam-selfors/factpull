# hotdocs-criterion: sha256:a8aa71ac755bba5ee8c0a8e5eaa0e083083a6280a9ffcfad27bea6af2978d08b
import os
import sys

import build_task
import query_task


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing at " + repr(path)
    assert os.access(path, os.X_OK), "the real dmt command is not executable at " + repr(path)
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "sources").mkdir()
    toml_text = (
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
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")
    csv_text = (
        "customer_id,name,email\n"
        + "1,Ada,ada@example.com\n"
        + "2,Bob,bob@example.com\n"
        + "3,Cy,cy@example.com\n"
    )
    (ws / "sources" / "customers.csv").write_text(csv_text, encoding="utf-8")

    monkeypatch.chdir(ws)

    code = build_task.main(["build"], repo_root=str(repo_root))
    built = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + built.out + "\nstderr:\n" + built.err
    assert (ws / "factpull.duckdb").is_file()

    code = query_task.main(["query", "select count(*) from customers"], repo_root=str(repo_root))
    out = capsys.readouterr()
    assert code == 0, "query failed: " + out.err
    lines = [line for line in out.out.split("\n") if line != ""]
    assert lines, "query printed nothing"
    assert lines[-1] == "3", "query printed " + repr(out.out)