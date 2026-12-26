# hotdocs-criterion: sha256:5b71e4f83b9926c12b174ad2d71c936b9e1069116d5054397b3909e4211e279f
import csv
import os
import subprocess
import sys

import pytest

import build_task


SECRET = "leaked-value-123"
T_HEADER = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]
ODD_NAME = "{{ 7*7 }}.csv"


def real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not (os.path.isfile(path) and os.access(path, os.X_OK)):
        pytest.fail("the real dmt command is missing: " + path)
    return path


def make_workspace(tmp_path):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    toml = (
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
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(T_HEADER)
        w.writerow(["1", "a", "b", "c"])
    with open(sources / ODD_NAME, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["k"])
        w.writerow(["1"])
    return ws


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = make_workspace(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=str(repo_root))
    out = capsys.readouterr()
    assert code == 0, "build exit " + repr(code) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    import duckdb

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            "select column_index, comment from duckdb_columns() "
            "where schema_name = 'main' and table_name = 't' "
            "and database_name = current_database() "
            "order by column_index"
        ).fetchall()
        comments = [r[1] for r in rows]
        expected = ['From column "' + h + '".' for h in T_HEADER]
        assert comments == expected

        table_comments = [
            r[0]
            for r in con.execute(
                "select comment from duckdb_tables() where database_name = current_database()"
            ).fetchall()
        ]
        assert any(c is not None and ODD_NAME in c for c in table_comments), table_comments
    finally:
        con.close()

    erd = ws / "erd.mmd"
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(erd)],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, "dmt erd exit " + repr(result.returncode) + "\n" + result.stdout + "\n" + result.stderr

    leaking = []
    for dirpath, _dirnames, filenames in os.walk(str(ws)):
        for name in filenames:
            path = os.path.join(dirpath, name)
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as f:
                data = f.read()
            if SECRET.encode("utf-8") in data:
                leaking.append(os.path.relpath(path, str(ws)))
    assert leaking == [], "files holding the secret: " + repr(leaking)