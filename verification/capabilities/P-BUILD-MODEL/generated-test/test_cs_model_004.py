# hotdocs-criterion: sha256:968fd943ede140b51ac499b73e8baa88659133224ddcde841aa87fa8e950ceed
import csv
import os
import subprocess
import sys
from pathlib import Path

import duckdb

import build_task


SECRET = "leaked-value-123"
T_HEADER = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]
ODD_NAME = "{{ 7*7 }}.csv"


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt not found at " + repr(path)
    assert os.access(path, os.X_OK), "real dmt not executable at " + repr(path)
    return path


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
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
    _write_csv(sources / "t.csv", [T_HEADER, ["1", "a", "b", "c"]])
    _write_csv(sources / ODD_NAME, [["k"], ["1"]])

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_repo_root())
    captured = capsys.readouterr()
    assert code == 0, "build exited " + repr(code) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            "select comment from duckdb_columns() "
            "where table_name = 't' and database_name = current_database() "
            "order by column_index"
        ).fetchall()
        comments = [r[0] for r in rows]
        expected = ['From column "' + h + '".' for h in T_HEADER]
        assert comments == expected

        table_comments = [
            r[0]
            for r in con.execute(
                "select comment from duckdb_tables() where database_name = current_database()"
            ).fetchall()
        ]
        assert any(c is not None and ODD_NAME in c for c in table_comments), repr(table_comments)
    finally:
        con.close()

    out_path = str(ws / "erd.mmd")
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", out_path],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        env=dict(os.environ),
    )
    assert result.returncode == 0, (
        "dmt erd export exited " + repr(result.returncode)
        + "\nstdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )

    leaked = []
    for root, _dirs, files in os.walk(str(ws)):
        for name in files:
            p = os.path.join(root, name)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            with open(p, "rb") as fh:
                data = fh.read()
            if SECRET.encode("utf-8") in data:
                leaked.append(p)
    assert leaked == [], "secret leaked into: " + repr(leaked)