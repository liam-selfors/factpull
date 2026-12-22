# hotdocs-criterion: sha256:14e3c8c23771c6b50c5add6ff638bb017166637ddc3ac941302a13eaec9bc58c
import duckdb
import pytest

import record_loader


def _make_db(path):
    con = duckdb.connect(str(path))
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


def test_ac_load_006_failed_conversion_leaves_tables_unchanged(tmp_path):
    path = tmp_path / "build.duckdb"
    _make_db(path)

    batches = [
        _batch("a", [["2"]]),
        _batch("b", [["not a number"]]),
    ]

    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.load("duckdb", str(path), "", "main", batches)

    assert "not a number" in str(excinfo.value)

    con = duckdb.connect(str(path))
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


def test_ac_load_006_unreachable_duckdb_path_raises_load_error(tmp_path):
    path = tmp_path / "does-not-exist" / "nested" / "build.duckdb"
    assert not path.parent.exists()

    batches = [_batch("a", [["2"]])]

    with pytest.raises(record_loader.LoadError):
        record_loader.load("duckdb", str(path), "", "main", batches)