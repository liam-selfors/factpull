# hotdocs-criterion: sha256:bd414c892d007d3a95a28e94bc385506beb74f06f1c2c074a7b1502cf0c8d4ae
import csv
import os
import subprocess
import sys

import duckdb

import build_task


SECRET = "leaked-value-123"
HEADERS = ["id", "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}", "{# note #}"]


def real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing at " + repr(path)
    return path


def make_workspace(root):
    ws = root / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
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
        w.writerow(HEADERS)
        w.writerow(["1", "a", "b", "c"])
    with open(sources / "{{ 7*7 }}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["k"])
        w.writerow(["1"])
    return ws


def test_cs_model_004_source_text_never_acts_as_template(tmp_path, monkeypatch, capsys):
    dmt = real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_TEST_SECRET", SECRET)
    ws = make_workspace(tmp_path)

    code = build_task.main(["build", "--workspace", str(ws)])
    out = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + repr(out.out) + " stderr=" + repr(out.err)

    db_path = ws / "factpull.duckdb"
    assert db_path.is_file()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        col_rows = con.execute(
            "select comment from duckdb_columns() "
            "where database_name = current_database() and schema_name = 'main' "
            "and table_name = 't' order by column_index"
        ).fetchall()
        table_rows = con.execute(
            "select comment from duckdb_tables() where database_name = current_database()"
        ).fetchall()
    finally:
        con.close()

    expected = ['From column "' + h + '".' for h in HEADERS]
    assert [r[0] for r in col_rows] == expected
    comments = [r[0] for r in table_rows if r[0] is not None]
    assert any("{{ 7*7 }}.csv" in c for c in comments), comments

    env = dict(os.environ)
    env["FACTPULL_TEST_SECRET"] = SECRET
    result = subprocess.run(
        [dmt, "erd", "export", "--format", "mermaid", "--out", str(ws / "erd.mmd")],
        cwd=str(ws / "model"),
        env=env,
        capture_output=True,
    )
    assert result.returncode == 0, (
        "dmt erd export failed: stdout=" + repr(result.stdout) + " stderr=" + repr(result.stderr)
    )

    leaking = []
    for dirpath, _dirnames, filenames in os.walk(str(ws)):
        for name in filenames:
            path = os.path.join(dirpath, name)
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as f:
                data = f.read()
            if SECRET.encode("utf-8") in data:
                leaking.append(path)
    assert leaking == []