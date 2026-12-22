# hotdocs-criterion: sha256:475762301bddf179481c47afa314cf5c47f2d2f6014d517b63e6f94b9bf7b08f
import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


SECRET = "leaked-value-123"
T_HEADERS = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]
ODD_NAME = "{{ 7*7 }}.csv"


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + path)
    return path


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n"
    )
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")

    _write_csv(str(sources / "t.csv"), T_HEADERS, [["1", "a", "b", "c"]])
    _write_csv(str(sources / ODD_NAME), ["k"], [["1"]])

    monkeypatch.chdir(tmp_path)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    import duckdb

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        col_rows = con.execute(
            "select comment from duckdb_columns() "
            "where schema_name = 'main' and table_name = 't' and not internal "
            "order by column_index"
        ).fetchall()
        table_rows = con.execute(
            "select comment from duckdb_tables() where not internal"
        ).fetchall()
    finally:
        con.close()

    comments = [r[0] for r in col_rows]
    expected = ['From column "' + h + '".' for h in T_HEADERS]
    assert comments == expected

    table_comments = [r[0] for r in table_rows if r[0] is not None]
    assert any(ODD_NAME in c for c in table_comments), table_comments

    model_dir = ws / "model"
    out = ws / "erd.mmd"
    proc = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(out)],
        cwd=str(model_dir),
        capture_output=True,
        env=dict(os.environ),
    )
    assert proc.returncode == 0, (
        "stdout:\n" + proc.stdout.decode("utf-8", "replace")
        + "\nstderr:\n" + proc.stderr.decode("utf-8", "replace")
    )

    leaks = []
    for dirpath, _dirnames, filenames in os.walk(str(ws)):
        for name in filenames:
            full = os.path.join(dirpath, name)
            if os.path.islink(full) or not os.path.isfile(full):
                continue
            with open(full, "rb") as f:
                data = f.read()
            if SECRET.encode("utf-8") in data:
                leaks.append(full)
    assert leaks == []