# hotdocs-criterion: sha256:9d0bee3459576b411ec82cc35fde460773ad1a40a7498ec7228e3efb743ecd8e
import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


SECRET = "leaked-value-123"


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + path)
    return path


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def test_cs_model_004_no_template_injection(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    toml = (
        "[sources]\n"
        "paths = [" + '"sources"' + "]\n"
        "\n"
        "[model]\n"
        "provider = " + '"none"' + "\n"
        "\n"
        "[output]\n"
        "target = " + '"duckdb"' + "\n"
        "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    headers = [
        "id",
        "{{ env_var('FACTPULL_TEST_SECRET') }}",
        "{% if x %}",
        "{# note #}",
    ]
    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        writer.writerow(["1", "a", "b", "c"])

    other_name = "{{ 7*7 }}.csv"
    (sources / other_name).write_text("k\n1\n", encoding="utf-8")

    monkeypatch.chdir(ws)
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert rc == 0, "stdout:\n" + out.out + "\nstderr:\n" + out.err

    import duckdb

    db_path = str(ws / "factpull.duckdb")
    assert os.path.isfile(db_path)
    con = duckdb.connect(db_path, read_only=True)
    try:
        rows = con.execute(
            "select comment from duckdb_columns() "
            "where database_name = current_database() and schema_name = 'main' "
            "and table_name = 't' order by column_index"
        ).fetchall()
        table_comments = [
            r[0]
            for r in con.execute(
                "select comment from duckdb_tables() "
                "where database_name = current_database()"
            ).fetchall()
        ]
    finally:
        con.close()

    expected = ['From column "' + h + '".' for h in headers]
    assert [r[0] for r in rows] == expected
    assert any(c is not None and other_name in c for c in table_comments), table_comments

    erd_path = str(ws / "erd.mmd")
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", erd_path],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        env=dict(os.environ),
    )
    assert result.returncode == 0, "stdout:\n" + result.stdout + "\nstderr:\n" + result.stderr

    leaked = []
    for dirpath, _dirnames, filenames in os.walk(str(ws)):
        for name in filenames:
            p = os.path.join(dirpath, name)
            if not os.path.isfile(p):
                continue
            with open(p, "rb") as fh:
                data = fh.read()
            if SECRET.encode("utf-8") in data:
                leaked.append(p)
    assert leaked == []