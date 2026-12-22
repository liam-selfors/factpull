# hotdocs-criterion: sha256:cfd98da9a78e57e2aef1c481e7ff02c7a2f3caee3824d42c9390d6bbbc975334
import csv
import os
import subprocess
import sys
from pathlib import Path

import build_task


SECRET = "leaked-value-123"
T_HEADER = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]
ODD_NAME = "{{ 7*7 }}.csv"
SURROGATE_DESCRIPTION = "Row number in the source, from 1."


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    # The file "dmt" in the folder of the running interpreter, links not resolved.
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
    return path


def _make_workspace(root):
    ws = root / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    toml = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "target = \"duckdb\"\n"
        + "duckdb_path = \"factpull.duckdb\"\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(T_HEADER)
        writer.writerow(["1", "a", "b", "c"])

    with open(sources / ODD_NAME, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["k"])
        writer.writerow(["1"])
    return ws


def test_cs_model_004_source_text_is_never_rendered_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, (
        "factpull build exited " + repr(code)
        + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()

    import duckdb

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

    column_comments = [r[0] for r in rows if r[0] != SURROGATE_DESCRIPTION]
    expected = ['From column "' + h + '".' for h in T_HEADER]
    assert column_comments == expected

    assert any(c is not None and ODD_NAME in c for c in table_comments), table_comments

    out_path = ws / "erd.mmd"
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(out_path)],
        cwd=str(ws / "model"),
        capture_output=True,
        timeout=600,
    )
    assert result.returncode == 0, (
        "dmt erd export exited " + repr(result.returncode)
        + "\nstdout:\n" + result.stdout.decode("utf-8", "replace")
        + "\nstderr:\n" + result.stderr.decode("utf-8", "replace")
    )

    leaked = []
    for dirpath, _dirnames, filenames in os.walk(str(ws)):
        for name in filenames:
            full = os.path.join(dirpath, name)
            if not os.path.isfile(full):
                continue
            with open(full, "rb") as fh:
                data = fh.read()
            if SECRET.encode("utf-8") in data:
                leaked.append(full)
    assert leaked == [], "secret found in: " + repr(leaked)