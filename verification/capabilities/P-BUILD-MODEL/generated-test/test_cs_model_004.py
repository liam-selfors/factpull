# hotdocs-criterion: sha256:2be5e31d24d0dbd61dbc17d404cb54d4ecf48b6f9252fa87fd9c2e70725d7937
import csv
import os
import subprocess
import sys
from pathlib import Path

import duckdb

import build_task


SECRET = "leaked-value-123"
HEADERS = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing: " + path
    assert os.access(path, os.X_OK), "the real dmt command is not executable: " + path
    return path


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def test_cs_model_004_template_text_in_sources_stays_literal(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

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

    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(HEADERS)
        writer.writerow(["1", "a", "b", "c"])
    (sources / "{{ 7*7 }}.csv").write_text("k\n1\n", encoding="utf-8")

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_repo_root())
    out = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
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

    expected = ['From column "' + h + '".' for h in HEADERS]
    assert [r[0] for r in rows] == expected
    assert any(c is not None and "{{ 7*7 }}.csv" in c for c in table_comments), table_comments

    erd = ws / "erd.mmd"
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(erd)],
        cwd=str(ws / "model"),
        capture_output=True,
        timeout=600,
        env=dict(os.environ),
    )
    assert result.returncode == 0, (
        "dmt erd export failed:\nstdout:\n"
        + result.stdout.decode("utf-8", "replace")
        + "\nstderr:\n"
        + result.stderr.decode("utf-8", "replace")
    )

    leaked = []
    for root, _dirs, files in os.walk(ws):
        for name in files:
            p = os.path.join(root, name)
            with open(p, "rb") as fh:
                if SECRET.encode("utf-8") in fh.read():
                    leaked.append(p)
    assert leaked == [], "secret found in: " + ", ".join(leaked)