# hotdocs-criterion: sha256:560a2715a1a8ada24b42719c103856d613f32e9b8d14d9161e951aa4938cc593
import duckdb

import query_task


def _make_workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    db_path = w / "data.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        con.execute("create table main.t (x INTEGER)")
        con.execute("insert into main.t values (1), (2)")
    finally:
        con.close()
    toml_text = "[output]\n" + "duckdb_path = " + '"data.duckdb"' + "\n"
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")
    return w


def test_query_falls_back_to_tool_root_and_reports_db_error_on_one_line(tmp_path, capsys):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    w = _make_workspace(tmp_path)

    capsys.readouterr()
    rc = query_task.main(
        ["query", "select sum(x) as s from t", "--no-header", "--workspace", str(w)],
        repo_root=str(r),
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert out == "3\n"

    rc = query_task.main(["query", "select * from nope", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 1
    assert out == ""
    assert err.startswith("factpull: ")
    assert "nope" in err
    assert err.endswith("\n")
    assert err.count("\n") == 1
    assert "\r" not in err