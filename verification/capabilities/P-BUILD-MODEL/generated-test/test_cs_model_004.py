# hotdocs-criterion: sha256:0db937261d049b5232ce8115a783467de2e43278536d0ba8ccc0a8fb806c255e
import csv
import os
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

import build_task


SECRET = "leaked-value-123"
HEADERS = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("real dmt command not found at " + repr(path))
    return path


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "sources").mkdir()
    toml = (
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    _write_csv(str(ws / "sources" / "t.csv"), HEADERS, [["1", "a", "b", "c"]])
    odd_name = "{{ 7*7 }}" + ".csv"
    _write_csv(str(ws / "sources" / odd_name), ["k"], [["1"]])

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        col_comments = [
            r[0]
            for r in con.execute(
                "select comment from duckdb_columns() where table_name = 't' "
                "and schema_name = 'main' order by column_index"
            ).fetchall()
        ]
        table_comments = [
            r[0] for r in con.execute("select comment from duckdb_tables()").fetchall()
        ]
    finally:
        con.close()

    expected = ['From column "' + h + '".' for h in HEADERS]
    assert col_comments == expected
    assert any(c is not None and odd_name in c for c in table_comments), table_comments

    model_dir = ws / "model"
    out = str(ws / "erd.mmd")
    env = dict(os.environ)
    env["FACTPULL_TEST_SECRET"] = SECRET
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", out],
        cwd=str(model_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, "stdout:\n" + result.stdout + "\nstderr:\n" + result.stderr

    leaking = []
    for root, _dirs, files in os.walk(str(ws)):
        for name in files:
            path = os.path.join(root, name)
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as fh:
                data = fh.read()
            if SECRET.encode("utf-8") in data:
                leaking.append(path)
    assert leaking == []