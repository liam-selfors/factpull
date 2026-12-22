# hotdocs-criterion: sha256:50b9b26c9fd5fa5c349c7fd77f85ef6f5fdea4bb62b6afc72ad3319075c5db17
import csv
import os
import subprocess
import sys
from pathlib import Path

import duckdb

import build_task


SECRET = "leaked-value-123"
HEADERS = [
    "id",
    "{{ env_var('FACTPULL_TEST_SECRET') }}",
    "{% if x %}",
    "{# note #}",
]
ODD_NAME = "{{ 7*7 }}.csv"


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing at " + repr(path)
    assert os.access(path, os.X_OK), "the real dmt command is not executable: " + repr(path)
    return path


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    (ws / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n",
        encoding="utf-8",
    )

    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(HEADERS)
        writer.writerow(["1", "a", "b", "c"])

    with open(sources / ODD_NAME, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["k"])
        writer.writerow(["1"])

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + repr(out.out) + " stderr=" + repr(out.err)

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        col_rows = con.execute(
            "select comment from duckdb_columns() "
            "where schema_name = 'main' and table_name = 't' "
            "order by column_index"
        ).fetchall()
        table_rows = con.execute("select comment from duckdb_tables()").fetchall()
    finally:
        con.close()

    expected = ['From column "' + h + '".' for h in HEADERS]
    assert [r[0] for r in col_rows] == expected

    table_comments = [r[0] for r in table_rows if r[0] is not None]
    assert any(ODD_NAME in c for c in table_comments), repr(table_comments)

    project_dir = ws / "model"
    erd_out = ws / "erd.mmd"
    env = dict(os.environ)
    env["FACTPULL_TEST_SECRET"] = SECRET
    proc = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(erd_out)],
        cwd=str(project_dir),
        env=env,
        capture_output=True,
        text=True,
        errors="replace",
    )
    assert proc.returncode == 0, "dmt erd export failed: stdout=" + repr(proc.stdout) + " stderr=" + repr(proc.stderr)

    leaks = []
    for root, _dirs, files in os.walk(str(ws)):
        for name in files:
            path = os.path.join(root, name)
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            with open(path, "rb") as f:
                data = f.read()
            if SECRET.encode("utf-8") in data:
                leaks.append(path)
    assert leaks == [], "secret leaked into: " + repr(leaks)