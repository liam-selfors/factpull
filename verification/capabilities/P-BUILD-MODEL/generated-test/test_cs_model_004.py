# hotdocs-criterion: sha256:d4c11427255ec9df0b04eab248e7999ff04bd759da438993c71c775b0956c1ff
import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


SECRET = "leaked-value-123"
HEADERS = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]
SURROGATE_DESCRIPTION = "Row number in the source, from 1."


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing at " + path)
    return path


def _make_workspace(tmp_path):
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
    with open(sources / "t.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADERS)
        writer.writerow(["1", "a", "b", "c"])
    with open(sources / "{{ 7*7 }}.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["k"])
        writer.writerow(["1"])
    return ws


def test_cs_model_004_source_text_never_acts_as_a_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=str(_tool_root()))
    captured = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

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
        table_comments = [r[0] for r in con.execute("select comment from duckdb_tables()").fetchall()]
    finally:
        con.close()

    comments = [r[0] for r in rows]
    if len(comments) == len(HEADERS) + 1 and comments[0] == SURROGATE_DESCRIPTION:
        comments = comments[1:]
    expected = ['From column "' + h + '".' for h in HEADERS]
    assert comments == expected

    assert any(c is not None and "{{ 7*7 }}.csv" in c for c in table_comments), table_comments

    model_dir = ws / "model"
    out = ws / "erd.mmd"
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(out)],
        cwd=str(model_dir),
        env=dict(os.environ),
        capture_output=True,
    )
    assert result.returncode == 0, (
        "dmt erd export failed:\nstdout:\n"
        + result.stdout.decode("utf-8", "replace")
        + "\nstderr:\n"
        + result.stderr.decode("utf-8", "replace")
    )

    leaked = []
    for root, _dirs, files in os.walk(ws):
        for name in files:
            path = os.path.join(root, name)
            with open(path, "rb") as handle:
                if SECRET.encode("utf-8") in handle.read():
                    leaked.append(path)
    assert leaked == []