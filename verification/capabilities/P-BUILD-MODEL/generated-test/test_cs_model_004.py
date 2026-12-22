# hotdocs-criterion: sha256:d78da85dbeab803d706efc7bfd718db87f34067f80fc641b404e987736d1bd02
import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


SECRET = "leaked-value-123"
HEADERS = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("real dmt command not found at " + path)
    return path


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _write_workspace(ws):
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
    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEADERS)
        w.writerow(["1", "a", "b", "c"])
    with open(sources / "{{ 7*7 }}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["k"])
        w.writerow(["1"])


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    _write_workspace(ws)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + out.out + "\nstderr:\n" + out.err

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
        table_comments = [r[0] for r in con.execute("select comment from duckdb_tables()").fetchall()]
    finally:
        con.close()

    expected = ['From column "' + h + '".' for h in HEADERS]
    assert col_comments == expected
    assert any(c is not None and "{{ 7*7 }}.csv" in c for c in table_comments), table_comments

    erd = ws / "erd.mmd"
    env = dict(os.environ)
    env["FACTPULL_TEST_SECRET"] = SECRET
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(erd)],
        cwd=str(ws / "model"),
        env=env,
        capture_output=True,
    )
    assert result.returncode == 0, (
        "dmt erd export failed:\n"
        + result.stdout.decode("utf-8", "replace")
        + "\n"
        + result.stderr.decode("utf-8", "replace")
    )

    leaked = []
    for root, _dirs, files in os.walk(ws):
        for name in files:
            p = os.path.join(root, name)
            with open(p, "rb") as f:
                if SECRET.encode("utf-8") in f.read():
                    leaked.append(p)
    assert leaked == []