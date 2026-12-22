# hotdocs-criterion: sha256:ec42ff303e5279c278bea6b39e889687054275db3ef4b347a41edbd67d444d77
import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


SECRET = "leaked-value-123"

T_HEADER = [
    "id",
    "{{ env_var('FACTPULL_TEST_SECRET') }}",
    "{% if x %}",
    "{# note #}",
]
T_ROW = ["1", "a", "b", "c"]

ODD_NAME = "{{ 7*7 }}.csv"


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not (os.path.isfile(path) and os.access(path, os.X_OK)):
        pytest.fail("the real dmt command is missing: no executable file at " + repr(path))
    return path


def _write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)


def test_cs_model_004_source_text_never_acts_as_a_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    ws.mkdir()
    sources = ws / "sources"
    sources.mkdir()

    toml_text = (
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")

    _write_csv(str(sources / "t.csv"), T_HEADER, [T_ROW])
    _write_csv(str(sources / ODD_NAME), ["k"], [["1"]])

    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, "build exited " + repr(code) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file(), "no database at " + str(db_path)

    import duckdb

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        col_rows = con.execute(
            "select column_index, comment from duckdb_columns() "
            "where database_name = current_database() and schema_name = 'main' and table_name = 't' "
            "order by column_index"
        ).fetchall()
        table_comments = [
            r[0]
            for r in con.execute(
                "select comment from duckdb_tables() where database_name = current_database()"
            ).fetchall()
        ]
    finally:
        con.close()

    comments = [r[1] for r in col_rows]
    expected = ['From column "' + h + '".' for h in T_HEADER]
    assert comments == expected, "column comments of t: " + repr(comments)

    assert any(c is not None and ODD_NAME in c for c in table_comments), (
        "no table comment contains " + repr(ODD_NAME) + ": " + repr(table_comments)
    )

    model_dir = ws / "model"
    erd_out = str(ws / "erd.mmd")
    proc = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", erd_out],
        cwd=str(model_dir),
        capture_output=True,
        text=True,
        env=dict(os.environ),
    )
    assert proc.returncode == 0, (
        "dmt erd export exited " + repr(proc.returncode)
        + "\nstdout:\n" + proc.stdout + "\nstderr:\n" + proc.stderr
    )

    leaked = []
    for root, _dirs, files in os.walk(str(ws)):
        for name in files:
            path = os.path.join(root, name)
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            with open(path, "rb") as fh:
                data = fh.read()
            if SECRET.encode("utf-8") in data:
                leaked.append(path)
    assert leaked == [], "files holding the secret: " + repr(leaked)