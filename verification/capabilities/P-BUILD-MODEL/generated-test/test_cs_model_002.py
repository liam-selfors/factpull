# hotdocs-criterion: sha256:ebfa7cde3cb17cb23e7911f8a78bf53de3d3b3638d39da889d024fa1b64aa306
import os
import sys

import build_task
import query_task


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    workspace = tmp_path / "ws"
    workspace.mkdir()
    sources = workspace / "sources"
    sources.mkdir()

    config_text = (
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (workspace / "factpull.toml").write_text(config_text, encoding="utf-8")

    csv_text = (
        "customer_id,name,email\n"
        + "1,Ada Lovelace,ada@example.com\n"
        + "2,Grace Hopper,grace@example.com\n"
        + "3,Alan Turing,alan@example.com\n"
    )
    (sources / "customers.csv").write_text(csv_text, encoding="utf-8")

    monkeypatch.chdir(workspace)
    repo_root = str(tmp_path / "repo")
    os.makedirs(repo_root, exist_ok=True)

    code = build_task.main(
        ["build", "--workspace", str(workspace)], repo_root=repo_root
    )
    build_out = capsys.readouterr()
    assert code == 0, (
        "build failed: exit " + repr(code)
        + "\nstdout:\n" + build_out.out
        + "\nstderr:\n" + build_out.err
    )
    assert (workspace / "factpull.duckdb").is_file()

    code = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(workspace)],
        repo_root=repo_root,
    )
    out = capsys.readouterr()
    assert code == 0, "query failed: stderr " + repr(out.err)
    lines = out.out.splitlines()
    assert len(lines) == 2, repr(out.out)
    assert lines[-1] == "3", repr(out.out)
    assert out.out.endswith("\n")