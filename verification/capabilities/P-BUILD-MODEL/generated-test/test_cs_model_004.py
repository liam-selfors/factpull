# hotdocs-criterion: sha256:3b88504eeff96179b0f31d82af63d2971962d2c8f0a97dab4e075c203a7202e2
import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


SECRET = "leaked-value-123"
SURROGATE_DESCRIPTION = "Row number in the source, from 1."


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + path)
    return path


def _write_workspace(ws):
    ws.mkdir()
    (ws / "factpull.toml").write_text(
        "[sources]\n"
        'paths = ["sources"]\n'
        "\n"
        "[model]\n"
        'provider = "none"\n'
        "\n"
        "[output]\n"
        'target = "duckdb"\n'
        'duckdb_path = "factpull.duckdb"\n',
        encoding="utf-8",
    )
    sources = ws / "sources"
    sources.mkdir()
    headers = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]
    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerow(["1", "a", "b", "c"])
    with open(sources / "{{ 7*7 }}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["k"])
        w.writerow(["1"])
    return headers


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    headers = _write_workspace(ws)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + repr(out.out) + " stderr=" + repr(out.err)

    import duckdb

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            "select comment from duckdb_columns() "
            "where schema_name = 'main' and table_name = 't' order by column_index"
        ).fetchall()
        table_comments = [r[0] for r in con.execute("select comment from duckdb_tables()").fetchall()]
    finally:
        con.close()

    comments = [r[0] for r in rows if r[0] != SURROGATE_DESCRIPTION]
    expected = ['From column "' + h + '".' for h in headers]
    assert comments == expected

    assert any(c is not None and "{{ 7*7 }}.csv" in c for c in table_comments), table_comments

    model_dir = ws / "model"
    assert model_dir.is_dir()
    erd = ws / "erd.mmd"
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(erd)],
        cwd=str(model_dir),
        capture_output=True,
        env=dict(os.environ),
    )
    assert result.returncode == 0, (
        "dmt erd export failed: stdout=" + repr(result.stdout) + " stderr=" + repr(result.stderr)
    )

    leaked = []
    for root, _dirs, files in os.walk(ws):
        for name in files:
            path = os.path.join(root, name)
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as f:
                if SECRET.encode("utf-8") in f.read():
                    leaked.append(path)
    assert leaked == []