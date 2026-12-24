# hotdocs-criterion: sha256:418c57b4463fed38e7b2711577d9931d7857e6c2f1aaf493c794410f8a125d17
import csv
import os
import subprocess
import sys

import pytest

import build_task


SECRET = "leaked-value-123"


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing at " + path)
    return path


def _write_workspace(ws):
    os.makedirs(os.path.join(ws, "sources"))
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n"
    )
    with open(os.path.join(ws, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write(toml)
    headers = [
        "id",
        "{{ env_var('FACTPULL_TEST_SECRET') }}",
        "{% if x %}",
        "{# note #}",
    ]
    with open(os.path.join(ws, "sources", "t.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerow(["1", "a", "b", "c"])
    with open(os.path.join(ws, "sources", "{{ 7*7 }}.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["k"])
        w.writerow(["1"])
    return headers


def test_cs_model_004_template_text_stays_literal(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = str(tmp_path / "ws")
    headers = _write_workspace(ws)
    repo_root = str(tmp_path / "repo")
    os.makedirs(repo_root)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", ws], repo_root=repo_root)
    out = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    import duckdb

    db_path = os.path.join(ws, "factpull.duckdb")
    assert os.path.isfile(db_path)
    con = duckdb.connect(db_path, read_only=True)
    try:
        rows = con.execute(
            "select comment from duckdb_columns() "
            "where schema_name = 'main' and table_name = 't' "
            "order by column_index"
        ).fetchall()
        comments = [r[0] for r in rows]
        expected = ['From column "' + h + '".' for h in headers]
        assert comments == expected

        table_comments = [
            r[0] for r in con.execute("select comment from duckdb_tables()").fetchall()
        ]
        assert any(c is not None and "{{ 7*7 }}.csv" in c for c in table_comments), table_comments
    finally:
        con.close()

    model_dir = os.path.join(ws, "model")
    erd_path = os.path.join(ws, "erd.mmd")
    proc = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", erd_path],
        cwd=model_dir,
        env=dict(os.environ),
        capture_output=True,
    )
    assert proc.returncode == 0, (
        "dmt erd export failed:\nstdout:\n"
        + proc.stdout.decode("utf-8", "replace")
        + "\nstderr:\n"
        + proc.stderr.decode("utf-8", "replace")
    )

    leaks = []
    for root, dirs, files in os.walk(ws):
        for name in files:
            path = os.path.join(root, name)
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as f:
                data = f.read()
            if SECRET.encode("utf-8") in data:
                leaks.append(path)
    assert leaks == []