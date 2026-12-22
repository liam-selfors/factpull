# hotdocs-criterion: sha256:b3fc74db5d6c6627aab4d799dd0a8214320d6b4860f237b73f16a247f4ff2905
import csv
import os
import subprocess
import sys
from pathlib import Path

import duckdb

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

SURROGATE_DESCRIPTION = "Row number in the source, from 1."


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt not found at " + repr(path)
    return path


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    ws.mkdir()
    sources = ws / "sources"
    sources.mkdir()
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n"
    )
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")
    _write_csv(sources / "t.csv", T_HEADER, [T_ROW])
    _write_csv(sources / ODD_NAME, ["k"], [["1"]])

    monkeypatch.chdir(ws)
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert rc == 0, "build failed:\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        col_rows = con.execute(
            "select comment from duckdb_columns() "
            "where schema_name = 'main' and table_name = 't' "
            "order by column_index"
        ).fetchall()
        table_rows = con.execute(
            "select table_name, comment from duckdb_tables()"
        ).fetchall()
    finally:
        con.close()

    comments = [r[0] for r in col_rows if r[0] != SURROGATE_DESCRIPTION]
    expected = ['From column "' + h + '".' for h in T_HEADER]
    assert comments == expected

    table_comments = [r[1] for r in table_rows if r[1] is not None]
    assert any(ODD_NAME in c for c in table_comments), table_comments

    model_dir = ws / "model"
    out = ws / "erd.mmd"
    proc = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(out)],
        cwd=str(model_dir),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, "dmt erd export failed:\n" + proc.stdout + "\n" + proc.stderr

    leaks = []
    for root, _dirs, files in os.walk(str(ws)):
        for name in files:
            path = os.path.join(root, name)
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            with open(path, "rb") as fh:
                data = fh.read()
            if SECRET.encode("utf-8") in data:
                leaks.append(path)
    assert leaks == []