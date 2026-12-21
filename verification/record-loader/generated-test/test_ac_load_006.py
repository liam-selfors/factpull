# hotdocs-criterion: sha256:fb410e14fc21a92ba5058ca20e52d120ba8ca33ea712549fc0bb3229489f38d9
import os

import duckdb
import pytest

import record_loader


def _make_db(path):
    con = duckdb.connect(path)
    try:
        con.execute('CREATE TABLE main.a (id INTEGER)')
        con.execute('INSERT INTO main.a VALUES (1)')
        con.execute('CREATE TABLE main.b (id INTEGER)')
        con.execute('INSERT INTO main.b VALUES (5)')
    finally:
        con.close()


def _batch(entity, rows):
    return record_loader.RowBatch(
        entity=entity,
        columns=["id"],
        types=["integer"],
        rows=rows,
        provenance=[],
    )


def test_conversion_failure_rolls_back_every_table(tmp_path):
    path = str(tmp_path / "db.duckdb")
    _make_db(path)

    batches = [
        _batch("a", [["2"]]),
        _batch("b", [["not a number"]]),
    ]

    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.load("duckdb", path, "", "main", batches)

    assert "not a number" in str(excinfo.value)

    con = duckdb.connect(path)
    try:
        a_rows = con.execute('SELECT id FROM main.a ORDER BY id').fetchall()
        b_rows = con.execute('SELECT id FROM main.b ORDER BY id').fetchall()
        prov = con.execute(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_name = 'factpull_provenance'"
        ).fetchone()[0]
    finally:
        con.close()

    assert a_rows == [(1,)]
    assert b_rows == [(5,)]
    assert prov == 0


def test_path_in_missing_directory_raises_load_error(tmp_path):
    missing_dir = tmp_path / "does-not-exist"
    assert not missing_dir.exists()
    path = str(missing_dir / "db.duckdb")

    with pytest.raises(record_loader.LoadError):
        record_loader.load("duckdb", path, "", "main", [_batch("a", [["2"]])])

    assert not os.path.exists(path)