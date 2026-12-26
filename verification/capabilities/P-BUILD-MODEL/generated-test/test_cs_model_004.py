# hotdocs-criterion: sha256:5c8310302ba970001a81be0f5b42f679c84d0842dc37847a01d21eb207dbea0d
import csv
import os
import subprocess
import sys
from pathlib import Path

import build_task


SECRET = "leaked-value-123"


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing at " + path
    assert os.access(path, os.X_OK), "the real dmt command is not executable: " + path
    return path


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def test_cs_model_004_source_text_never_acts_as_a_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)

    toml_text = (
        "[sources]\n"
        + "paths = [" + '"sources"' + "]\n"
        + "\n"
        + "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")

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

    odd_name = "{{ 7*7 }}.csv"
    with open(sources / odd_name, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["k"])
        writer.writerow(["1"])

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, "build exited " + repr(code) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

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
        column_comments = [r[0] for r in rows]
        table_comments = [
            r[0] for r in con.execute("select comment from duckdb_tables()").fetchall()
        ]
    finally:
        con.close()

    expected = ['From column "' + h + '".' for h in headers]
    assert column_comments == expected

    assert any(c is not None and odd_name in c for c in table_comments), repr(table_comments)

    out_path = str(ws / "erd.mmd")
    model_dir = ws / "model"
    assert model_dir.is_dir()
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", out_path],
        cwd=str(model_dir),
        env=dict(os.environ),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        "dmt erd export exited " + repr(result.returncode)
        + "\nstdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )

    leaking = []
    for root, _dirs, files in os.walk(str(ws)):
        for name in files:
            path = os.path.join(root, name)
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            with open(path, "rb") as fh:
                data = fh.read()
            if SECRET.encode("utf-8") in data:
                leaking.append(path)
    assert leaking == [], "files holding the secret: " + repr(leaking)