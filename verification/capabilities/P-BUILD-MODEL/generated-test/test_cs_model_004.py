# hotdocs-criterion: sha256:b1fc12d8d730552fe52f3757c19ff7b0002ea00aa374a0789fb186eb722b478e
import csv
import os
import subprocess
import sys
from pathlib import Path

import build_task


SECRET = "leaked-value-123"
SECRET_HEADER = "{{ env_var('FACTPULL_TEST_SECRET') }}"
T_HEADERS = ["id", SECRET_HEADER, "{% if x %}", "{# note #}"]
ODD_FILE = "{{ 7*7 }}.csv"


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing: " + repr(path)
    assert os.access(path, os.X_OK), "the real dmt command is not executable: " + repr(path)
    return path


def _make_workspace(tmp_path):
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
    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(T_HEADERS)
        writer.writerow(["1", "a", "b", "c"])
    with open(sources / ODD_FILE, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["k"])
        writer.writerow(["1"])
    return ws


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)
    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(ws)

    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert rc == 0, "build failed: rc=" + repr(rc) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    import duckdb

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            "select comment from duckdb_columns() "
            "where table_name = 't' and schema_name = 'main' and not internal "
            "order by column_index"
        ).fetchall()
        comments = [r[0] for r in rows]
        expected = ['From column "' + h + '".' for h in T_HEADERS]
        assert comments == expected

        table_comments = [
            r[0] for r in con.execute("select comment from duckdb_tables()").fetchall()
        ]
        assert any(c is not None and ODD_FILE in c for c in table_comments), repr(table_comments)
    finally:
        con.close()

    erd = ws / "erd.mmd"
    proc = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(erd)],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        env=dict(os.environ),
    )
    assert proc.returncode == 0, "dmt erd export failed:\n" + proc.stdout + "\n" + proc.stderr

    leaking = []
    for root, _dirs, files in os.walk(ws):
        for name in files:
            p = os.path.join(root, name)
            if not os.path.isfile(p):
                continue
            with open(p, "rb") as fh:
                data = fh.read()
            if SECRET.encode("utf-8") in data:
                leaking.append(p)
    assert leaking == [], "files hold the secret: " + repr(leaking)