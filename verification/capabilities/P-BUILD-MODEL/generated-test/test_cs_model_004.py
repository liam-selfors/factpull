# hotdocs-criterion: sha256:86c9163116957066d36cf102497894521ddb88182d9c8dee6830d830ce71a003
import csv
import os
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

import build_task


SECRET = "leaked-value-123"
T_HEADERS = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]
ODD_NAME = "{{ 7*7 }}.csv"


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("real dmt command not found at " + repr(path))
    return path


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _make_workspace(ws):
    ws.mkdir(parents=True, exist_ok=True)
    toml = (
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    sources = ws / "sources"
    sources.mkdir()
    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(T_HEADERS)
        writer.writerow(["1", "a", "b", "c"])
    with open(sources / ODD_NAME, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["k"])
        writer.writerow(["1"])


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    _make_workspace(ws)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + repr(out.out) + " stderr=" + repr(out.err)

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            "select column_name, comment from duckdb_columns() "
            "where table_name = 't' and schema_name = 'main' order by column_index"
        ).fetchall()
        table_comments = [
            r[0] for r in con.execute("select comment from duckdb_tables()").fetchall()
        ]
    finally:
        con.close()

    comments = [r[1] for r in rows]
    expected = ['From column "' + h + '".' for h in T_HEADERS]
    assert comments == expected, repr(rows)
    assert any(c is not None and ODD_NAME in c for c in table_comments), repr(table_comments)

    model_dir = ws / "model"
    erd_out = str(ws / "erd.mmd")
    proc = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", erd_out],
        cwd=str(model_dir),
        env=dict(os.environ),
        capture_output=True,
        text=True,
        errors="replace",
    )
    assert proc.returncode == 0, "dmt erd export failed: stdout=" + repr(proc.stdout) + " stderr=" + repr(proc.stderr)

    leaked = []
    for root, _dirs, files in os.walk(str(ws)):
        for name in files:
            p = os.path.join(root, name)
            if not os.path.isfile(p):
                continue
            with open(p, "rb") as fh:
                data = fh.read()
            if SECRET.encode("utf-8") in data:
                leaked.append(p)
    assert leaked == [], "secret found in: " + repr(leaked)