# hotdocs-criterion: sha256:39b7e2dd92909cf1fa422ba37f16adf544f8e4f5b2e4cff967d263b64de4c752
import os

import duckdb
import pytest

import record_loader


def make_batch(entity, rows):
    return record_loader.RowBatch(
        entity=entity,
        columns=["id"],
        types=["integer"],
        rows=rows,
        provenance=[],
    )


def table_ids(path, table):
    con = duckdb.connect(path)
    try:
        return [r[0] for r in con.execute('SELECT id FROM main."' + table + '" ORDER BY id').fetchall()]
    finally:
        con.close()


def provenance_exists(path):
    con = duckdb.connect(path)
    try:
        n = con.execute(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_name = 'factpull_provenance'"
        ).fetchone()[0]
        return n > 0
    finally:
        con.close()


def test_failed_conversion_leaves_every_table_unchanged(tmp_path):
    path = str(tmp_path / "build.duckdb")
    con = duckdb.connect(path)
    try:
        con.execute("CREATE TABLE main.a (id INTEGER)")
        con.execute("INSERT INTO main.a VALUES (1)")
        con.execute("CREATE TABLE main.b (id INTEGER)")
        con.execute("INSERT INTO main.b VALUES (5)")
    finally:
        con.close()

    batches = [
        make_batch("a", [["2"]]),
        make_batch("b", [["not a number"]]),
    ]

    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.load("duckdb", path, "", "main", batches, repo_root=str(tmp_path))

    assert "not a number" in str(excinfo.value)
    assert table_ids(path, "a") == [1]
    assert table_ids(path, "b") == [5]
    assert not provenance_exists(path)


def test_duckdb_path_in_missing_directory_raises_load_error(tmp_path):
    path = os.path.join(str(tmp_path), "no", "such", "directory", "build.duckdb")
    assert not os.path.exists(os.path.dirname(path))

    batches = [make_batch("a", [["2"]])]

    with pytest.raises(record_loader.LoadError):
        record_loader.load("duckdb", path, "", "main", batches, repo_root=str(tmp_path))