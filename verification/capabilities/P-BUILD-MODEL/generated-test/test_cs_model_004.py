# hotdocs-criterion: sha256:dd6c8550109c21d2b420282dcc1079a6e54a4b2bf9dfaca30f83f9c0cec3dc7f
import csv
import os
import subprocess
import sys
from pathlib import Path

import build_task


SECRET = "leaked-value-123"
HEADERS = [
    "id",
    "{{ env_var('FACTPULL_TEST_SECRET') }}",
    "{% if x %}",
    "{# note #}",
]


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing at " + path
    assert os.access(path, os.X_OK), "the real dmt command is not executable: " + path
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
    (ws / "factpull.toml").write_text(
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
    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(HEADERS)
        writer.writerow(["1", "a", "b", "c"])
    with open(sources / "{{ 7*7 }}.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["k"])
        writer.writerow(["1"])

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, "build failed\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    import duckdb

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            "select comment from duckdb_columns() "
            "where table_name = 't' and schema_name = 'main' "
            "order by column_index"
        ).fetchall()
        table_comments = [r[0] for r in con.execute(
            "select comment from duckdb_tables()"
        ).fetchall()]
    finally:
        con.close()

    expected = ['From column "' + h + '".' for h in HEADERS]
    assert [r[0] for r in rows] == expected
    assert any(c is not None and "{{ 7*7 }}.csv" in c for c in table_comments), table_comments

    out_path = ws / "erd.mmd"
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(out_path)],
        cwd=str(ws / "model"),
        env=dict(os.environ),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, "dmt erd export failed\nstdout:\n" + result.stdout + "\nstderr:\n" + result.stderr

    leaking = []
    for root, _dirs, files in os.walk(ws):
        for name in files:
            p = os.path.join(root, name)
            if not os.path.isfile(p):
                continue
            with open(p, "rb") as fh:
                if SECRET.encode("utf-8") in fh.read():
                    leaking.append(p)
    assert leaking == [], "files hold the secret: " + repr(leaking)