# hotdocs-criterion: sha256:395efe83c827812001c91e4d179c98b56544df6817adc7236a437e1d6378eefd
import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


SECRET = "leaked-value-123"


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("real dmt not found at " + repr(path))
    return path


def test_cs_model_004_template_text_in_sources_stays_literal(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    (ws / "factpull.toml").write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n",
        encoding="utf-8",
    )

    headers = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]
    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerow(["1", "a", "b", "c"])

    odd_name = "{{ 7*7 }}" + ".csv"
    with open(sources / odd_name, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["k"])
        w.writerow(["1"])

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    import duckdb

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

    expected = ['From column "' + h + '".' for h in headers]
    assert col_comments == expected
    assert any(c is not None and "{{ 7*7 }}.csv" in c for c in table_comments), table_comments

    out_path = ws / "erd.mmd"
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(out_path)],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, "dmt erd export failed:\n" + result.stdout + "\n" + result.stderr

    leaks = []
    for root, _dirs, files in os.walk(ws):
        for name in files:
            p = os.path.join(root, name)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            with open(p, "rb") as f:
                data = f.read()
            if SECRET.encode("utf-8") in data:
                leaks.append(p)
    assert leaks == []