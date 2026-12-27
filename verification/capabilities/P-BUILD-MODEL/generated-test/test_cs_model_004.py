# hotdocs-criterion: sha256:e97fff034490e264604fa3bdbc6736e13270d2b826e38d3b85df82790651521b
import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


SECRET = "leaked-value-123"
HEADERS = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]
ODD_NAME = "{{ 7*7 }}.csv"


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("real dmt not found at " + path)
    return path


def _make_workspace(tmp_path):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    with open(sources / "t.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(HEADERS)
        w.writerow(["1", "a", "b", "c"])
    with open(sources / ODD_NAME, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["k"])
        w.writerow(["1"])
    return ws


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)
    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build failed:\nSTDOUT:\n" + out.out + "\nSTDERR:\n" + out.err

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

    expected = ['From column "' + h + '".' for h in HEADERS]
    assert [r[0] for r in rows] == expected
    assert any(c is not None and ODD_NAME in c for c in table_comments), table_comments

    model_dir = ws / "model"
    assert model_dir.is_dir()
    erd = ws / "erd.mmd"
    env = dict(os.environ)
    env["FACTPULL_TEST_SECRET"] = SECRET
    res = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(erd)],
        cwd=str(model_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, "dmt erd export failed:\n" + res.stdout + "\n" + res.stderr

    leaks = []
    for root, _dirs, files in os.walk(ws):
        for name in files:
            p = os.path.join(root, name)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            with open(p, "rb") as fh:
                if SECRET.encode("utf-8") in fh.read():
                    leaks.append(p)
    assert leaks == []