# hotdocs-criterion: sha256:c92e9fe672a395abf94c1e12ad46944adcafd9061642a9736bab26eb4df800a9
import csv
import os
import subprocess
import sys
from pathlib import Path

import build_task


SECRET = "leaked-value-123"
HEADER = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing: " + path
    assert os.access(path, os.X_OK), "the real dmt command is not executable: " + path
    return path


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)

    ws = tmp_path / "ws"
    ws.mkdir()
    sources = ws / "sources"
    sources.mkdir()
    (ws / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n",
        encoding="utf-8",
    )

    with open(sources / "t.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerow(["1", "a", "b", "c"])

    other_name = "{{ 7*7 }}.csv"
    with open(sources / other_name, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["k"])
        w.writerow(["1"])

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + repr(out.out) + " stderr=" + repr(out.err)

    import duckdb

    db_path = str(ws / "factpull.duckdb")
    assert os.path.isfile(db_path)
    con = duckdb.connect(db_path, read_only=True)
    try:
        col_rows = con.execute(
            "select comment from duckdb_columns() "
            "where schema_name = 'main' and table_name = 't' "
            "order by column_index"
        ).fetchall()
        table_rows = con.execute("select comment from duckdb_tables()").fetchall()
    finally:
        con.close()

    comments = [r[0] for r in col_rows]
    expected = ['From column "' + h + '".' for h in HEADER]
    assert comments == expected

    table_comments = [r[0] for r in table_rows if r[0] is not None]
    assert any("{{ 7*7 }}.csv" in c for c in table_comments), repr(table_comments)

    model_dir = ws / "model"
    assert model_dir.is_dir()
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(ws / "erd.mmd")],
        cwd=str(model_dir),
        capture_output=True,
        env=dict(os.environ),
    )
    assert result.returncode == 0, (
        "dmt erd export failed: stdout=" + repr(result.stdout) + " stderr=" + repr(result.stderr)
    )

    leaking = []
    for root, _dirs, files in os.walk(str(ws)):
        for name in files:
            path = os.path.join(root, name)
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            with open(path, "rb") as f:
                data = f.read()
            if SECRET.encode("utf-8") in data:
                leaking.append(path)
    assert leaking == []