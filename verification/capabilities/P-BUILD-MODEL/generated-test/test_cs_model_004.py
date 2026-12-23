# hotdocs-criterion: sha256:bc1cfbecace11138816729a127cda9ccdc71d49ca788dd4c17cba71b58161ffb
"""CS-MODEL-004: template-like text from sources never acts as a template.

The real dmt renders every project file as a Jinja template. Headers and file
names that look like Jinja must come through literally, and an env_var()
expression in a header must never leak the variable's value into any file.
"""
import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task

SECRET = "leaked-value-123"

HEADERS = [
    "id",
    "{{ env_var('FACTPULL_TEST_SECRET') }}",
    "{% if x %}",
    "{# note #}",
]


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    # The folder of the running interpreter, links not resolved.
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + path)
    return path


def test_cs_model_004_template_text_stays_literal_and_secret_does_not_leak(
    tmp_path, monkeypatch, capsys
):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)

    toml_text = (
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")

    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(HEADERS)
        writer.writerow(["1", "a", "b", "c"])

    odd_name = "{{ 7*7 }}.csv"
    with open(sources / odd_name, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["k"])
        writer.writerow(["1"])

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build exited " + repr(code) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err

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
        comments = [r[0] for r in rows]
        expected = ['From column "' + h + '".' for h in HEADERS]
        assert comments == expected

        table_comments = [
            r[0] for r in con.execute("select comment from duckdb_tables()").fetchall()
        ]
        assert any(c is not None and odd_name in c for c in table_comments), table_comments
    finally:
        con.close()

    erd_path = ws / "erd.mmd"
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(erd_path)],
        cwd=str(ws / "model"),
        capture_output=True,
        env=dict(os.environ),
    )
    assert result.returncode == 0, (
        "dmt erd export exited " + repr(result.returncode)
        + "\nstdout:\n" + result.stdout.decode("utf-8", "replace")
        + "\nstderr:\n" + result.stderr.decode("utf-8", "replace")
    )

    leaking = []
    for root, _dirs, files in os.walk(str(ws)):
        for name in files:
            path = os.path.join(root, name)
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as f:
                data = f.read()
            if SECRET.encode("utf-8") in data:
                leaking.append(path)
    assert leaking == []