# hotdocs-criterion: sha256:560991d9497dff3e2c8656b9be10503e88b92a840a68d5775bd116c7385ef41b
"""CS-MODEL-002: after "factpull build" from customers.csv holding 3 rows,
"factpull query 'select count(*) from customers'" prints 3."""

import os
import sys
from pathlib import Path

import build_task
import query_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    # The real dmt command, as CS-MODEL-003 finds it: the file "dmt" in the
    # folder of the running Python interpreter, links not resolved.
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)

    (workspace / "factpull.toml").write_text(
        "[model]\n"
        "provider = " + '"none"' + "\n"
        "\n"
        "[output]\n"
        "target = " + '"duckdb"' + "\n"
        "duckdb_path = " + '"factpull.duckdb"' + "\n",
        encoding="utf-8",
    )
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ann Smith,ann@example.com\n"
        "2,Bob Jones,bob@example.com\n"
        "3,Cy Brown,cy@example.com\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("FACTPULL_DMT", _real_dmt())
    monkeypatch.chdir(workspace)
    root = _tool_root()

    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=root)
    build_out = capsys.readouterr()
    assert code == 0, (
        "factpull build failed: exit " + repr(code)
        + "\nstdout:\n" + build_out.out + "\nstderr:\n" + build_out.err
    )
    assert (workspace / "factpull.duckdb").is_file()

    code = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(workspace)],
        repo_root=root,
    )
    out = capsys.readouterr()
    assert code == 0, "query failed: " + repr(out.err)

    lines = out.out.splitlines()
    # A header line with the column name, then the one row: the count.
    assert len(lines) == 2, repr(out.out)
    assert lines[1] == "3", repr(out.out)