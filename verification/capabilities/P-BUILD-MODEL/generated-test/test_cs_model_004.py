# hotdocs-criterion: sha256:97032a96e48e95845ffc92abf06154170f9fb3f9c40b11b8e64ddfa1317f6f6f
"""CS-MODEL-004: template-like source text never acts as a template.

The real dmt (the file "dmt" beside the running Python interpreter) builds
a workspace whose CSV headers and file names look like Jinja. The column and
table comments must hold that text literally. After an ERD export, no file
in the workspace may contain the value of an environment variable that a
header tried to read.
"""

import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


SECRET = "leaked-value-123"

HEADER = [
    "id",
    "{{ env_var('FACTPULL_TEST_SECRET') }}",
    "{% if x %}",
    "{# note #}",
]

SURROGATE_COMMENT = "Row number in the source, from 1."


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + repr(path))
    return path


def _write_workspace(ws):
    ws.mkdir(parents=True, exist_ok=True)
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
    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(HEADER)
        writer.writerow(["1", "a", "b", "c"])
    with open(sources / "{{ 7*7 }}.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["k"])
        writer.writerow(["1"])


def test_cs_model_004_template_text_stays_literal_and_secret_never_leaks(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    _write_workspace(ws)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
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
    # A surrogate key column, if the model added one, is not a header column.
    header_comments = [c for c in comments if c != SURROGATE_COMMENT]
    expected = ['From column "' + h + '".' for h in HEADER]
    assert header_comments == expected, repr(comments)

    assert any(c is not None and "{{ 7*7 }}.csv" in c for c in table_comments), repr(table_comments)

    out_path = ws / "erd.mmd"
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(out_path)],
        cwd=str(ws / "model"),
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
    for dirpath, _dirnames, filenames in os.walk(str(ws)):
        for name in filenames:
            path = os.path.join(dirpath, name)
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as fh:
                data = fh.read()
            if SECRET.encode("utf-8") in data:
                leaked.append(path)
    assert leaked == [], "secret found in: " + repr(leaked)