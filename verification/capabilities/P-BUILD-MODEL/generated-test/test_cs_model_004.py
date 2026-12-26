# hotdocs-criterion: sha256:882e3a1464e618356f367b821781f3882697fa92e88e62ce6d4f6067b8e4a1bb
import csv
import os
import subprocess
import sys
from pathlib import Path

import duckdb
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
        pytest.fail("the real dmt command is missing: " + path)
    return path


def _write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(r)


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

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

    _write_csv(sources / "t.csv", T_HEADER, [T_ROW])
    _write_csv(sources / ODD_NAME, ["k"], [["1"]])

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build failed\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        col_comments = [
            r[0]
            for r in con.execute(
                "select comment from duckdb_columns() "
                "where schema_name = 'main' and table_name = 't' "
                "order by column_index"
            ).fetchall()
        ]
        table_comments = [
            r[0] for r in con.execute("select comment from duckdb_tables()").fetchall()
        ]
    finally:
        con.close()

    expected = ['From column "' + h + '".' for h in T_HEADER]
    assert col_comments == expected
    assert any(c is not None and ODD_NAME in c for c in table_comments), table_comments

    model_dir = ws / "model"
    erd = ws / "erd.mmd"
    proc = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(erd)],
        cwd=str(model_dir),
        capture_output=True,
        text=True,
        timeout=600,
        env=dict(os.environ),
    )
    assert proc.returncode == 0, "dmt erd export failed\nstdout:\n" + proc.stdout + "\nstderr:\n" + proc.stderr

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
    assert leaking == []