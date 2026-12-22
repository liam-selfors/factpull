# hotdocs-criterion: sha256:8686744c2922bfd3c65c4f0ab37b4c84d1091bb541f0d461c71a291a2073ab37
import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


SECRET = "leaked-value-123"
HEADERS = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("real dmt command not found at " + repr(path))
    return path


def _write_workspace(ws):
    ws.mkdir(parents=True, exist_ok=True)
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "target = \"duckdb\"\n"
        + "duckdb_path = \"factpull.duckdb\"\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    sources = ws / "sources"
    sources.mkdir()
    with open(sources / "t.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(HEADERS)
        w.writerow(["1", "a", "b", "c"])
    with open(sources / "{{ 7*7 }}.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["k"])
        w.writerow(["1"])


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    _write_workspace(ws)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    assert code == 0

    import duckdb

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        col_comments = [
            r[0]
            for r in con.execute(
                "select comment from duckdb_columns() "
                "where table_name = 't' and schema_name = 'main' "
                "order by column_index"
            ).fetchall()
        ]
        table_comments = [
            r[0] for r in con.execute("select comment from duckdb_tables()").fetchall()
        ]
    finally:
        con.close()

    expected = ['From column "' + h + '".' for h in HEADERS]
    assert col_comments == expected
    assert any(c is not None and "{{ 7*7 }}.csv" in c for c in table_comments), table_comments

    out = ws / "erd.mmd"
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(out)],
        cwd=str(ws / "model"),
        env=dict(os.environ),
        capture_output=True,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)

    secret_bytes = b"leaked-value-123"
    offenders = []
    for root, _dirs, files in os.walk(ws):
        for name in files:
            path = os.path.join(root, name)
            if os.path.isfile(path):
                with open(path, "rb") as fh:
                    if secret_bytes in fh.read():
                        offenders.append(path)
    assert offenders == []