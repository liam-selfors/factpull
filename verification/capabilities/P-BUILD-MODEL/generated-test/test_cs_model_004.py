# hotdocs-criterion: sha256:7d5ce8d524e971350a6c4b80b6583b51c9785ce33ca144a03ef6b21346704c1f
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


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing at " + repr(path)
    assert os.access(path, os.X_OK), "the real dmt command is not executable at " + repr(path)
    return path


def _write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n",
        encoding="utf-8",
    )
    sources = ws / "sources"
    sources.mkdir()
    _write_csv(sources / "t.csv", T_HEADER, [T_ROW])
    _write_csv(sources / ODD_NAME, ["k"], [["1"]])

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        col_rows = con.execute(
            "select comment from duckdb_columns() "
            "where table_name = 't' and schema_name = 'main' "
            "order by column_index"
        ).fetchall()
        table_rows = con.execute("select comment from duckdb_tables()").fetchall()
    finally:
        con.close()

    expected = ['From column "' + h + '".' for h in T_HEADER]
    assert [r[0] for r in col_rows] == expected

    table_comments = [r[0] for r in table_rows if r[0] is not None]
    assert any(ODD_NAME in c for c in table_comments), table_comments

    out_path = ws / "erd.mmd"
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(out_path)],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, "dmt erd export failed:\n" + result.stdout + "\n" + result.stderr

    leaking = []
    for root, _dirs, files in os.walk(str(ws)):
        for name in files:
            p = os.path.join(root, name)
            if not os.path.isfile(p):
                continue
            with open(p, "rb") as f:
                data = f.read()
            if SECRET.encode("utf-8") in data:
                leaking.append(p)
    assert leaking == [], "secret found in: " + repr(leaking)