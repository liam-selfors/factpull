# hotdocs-criterion: sha256:c83740b7264ee4854e9e2ca504f8079340fc2b40b2b10fff93c9b506c447d6cf
import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


SECRET = "leaked-value-123"
HEADERS = [
    "id",
    "{{ env_var('FACTPULL_TEST_SECRET') }}",
    "{% if x %}",
    "{# note #}",
]
ODD_NAME = "{{ 7*7 }}.csv"


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + repr(path))
    return path


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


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
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")

    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEADERS)
        w.writerow(["1", "a", "b", "c"])

    with open(sources / ODD_NAME, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["k"])
        w.writerow(["1"])

    monkeypatch.chdir(ws)
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert rc == 0, "build failed: stdout=" + repr(captured.out) + " stderr=" + repr(captured.err)

    import duckdb

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            "select comment from duckdb_columns() "
            "where schema_name = 'main' and table_name = 't' "
            "order by column_index"
        ).fetchall()
        table_comments = [
            r[0]
            for r in con.execute("select comment from duckdb_tables()").fetchall()
        ]
    finally:
        con.close()

    comments = [r[0] for r in rows]
    expected = ['From column "' + h + '".' for h in HEADERS]
    assert comments == expected

    assert any(c is not None and ODD_NAME in c for c in table_comments), repr(table_comments)

    model_dir = ws / "model"
    out = ws / "erd.mmd"
    proc = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(out)],
        cwd=str(model_dir),
        env=dict(os.environ),
        capture_output=True,
    )
    assert proc.returncode == 0, (
        "dmt erd export failed: stdout=" + repr(proc.stdout) + " stderr=" + repr(proc.stderr)
    )

    leaked = []
    for root, _dirs, files in os.walk(ws):
        for name in files:
            p = os.path.join(root, name)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            with open(p, "rb") as fh:
                data = fh.read()
            if SECRET.encode("utf-8") in data:
                leaked.append(p)
    assert leaked == [], "secret found in: " + repr(leaked)