# hotdocs-criterion: sha256:2277b1b9568310f369d5aaf591b275ca69ca1117f0e9f3a3e161985149b26d73
import duckdb

import query_task


def _make_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    db_path = w / "data.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        con.execute("create table main.customers (customer_id INTEGER, name VARCHAR)")
        con.execute("insert into main.customers values (1, 'Ada'), (2, NULL), (3, 'Cy')")
    finally:
        con.close()
    toml_text = "[output]\n" + "duckdb_path = " + '"' + "data.duckdb" + '"' + "\n"
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")
    return str(w)


def test_ac_query_001_count_with_header(tmp_path, capsys):
    w = _make_workspace(tmp_path)
    rc = query_task.main(["query", "select count(*) as n from customers", "--workspace", w])
    captured = capsys.readouterr()
    assert rc == 0
    assert captured.out == "n\n3\n"


def test_ac_query_001_rows_no_header(tmp_path, capsys):
    w = _make_workspace(tmp_path)
    rc = query_task.main(
        ["query", "select * from customers order by 1", "--workspace", w, "--no-header"]
    )
    captured = capsys.readouterr()
    assert rc == 0
    assert captured.out == "1\tAda\n2\t\n3\tCy\n"


def test_ac_query_001_database_error(tmp_path, capsys):
    w = _make_workspace(tmp_path)
    rc = query_task.main(["query", "select * from nope", "--workspace", w])
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.err.startswith("factpull: ")