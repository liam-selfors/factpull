# hotdocs-criterion: sha256:66c56f724070ade49c04646b674036d294f4d8a0bf9bad156d1507c68895de5b
import csv
import os
import subprocess
import sys
from pathlib import Path

import duckdb

import build_task


SECRET = "leaked-value-123"
T_HEADER = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]
SECOND_SOURCE = "{{ 7*7 }}.csv"


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt not found at " + path
    assert os.access(path, os.X_OK), "real dmt at " + path + " is not executable"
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
    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(T_HEADER)
        w.writerow(["1", "a", "b", "c"])
    with open(sources / SECOND_SOURCE, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["k"])
        w.writerow(["1"])
    return ws


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = _make_workspace(tmp_path)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + captured.out + " stderr=" + captured.err

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            "select comment from duckdb_columns() "
            "where table_name = 't' and schema_name = 'main' "
            "order by column_index"
        ).fetchall()
        comments = [r[0] for r in rows]
        expected = ['From column "' + h + '".' for h in T_HEADER]
        assert comments == expected

        table_comments = [
            r[0] for r in con.execute("select comment from duckdb_tables()").fetchall()
        ]
        assert any(c is not None and SECOND_SOURCE in c for c in table_comments), table_comments
    finally:
        con.close()

    out = ws / "erd.mmd"
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(out)],
        cwd=str(ws / "model"),
        env=dict(os.environ),
        capture_output=True,
    )
    assert result.returncode == 0, (
        "dmt erd export failed: stdout="
        + result.stdout.decode("utf-8", "replace")
        + " stderr="
        + result.stderr.decode("utf-8", "replace")
    )

    leaked = []
    for root, _dirs, files in os.walk(str(ws)):
        for name in files:
            p = os.path.join(root, name)
            if not os.path.isfile(p):
                continue
            with open(p, "rb") as f:
                data = f.read()
            if SECRET.encode("utf-8") in data:
                leaked.append(p)
    assert leaked == []