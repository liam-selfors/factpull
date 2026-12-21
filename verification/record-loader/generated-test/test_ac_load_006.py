# hotdocs-criterion: sha256:19e9610602d6b949c1f42db1c27be7dedff986f4487933c3a5141f5e47062509
import duckdb
import pytest

import record_loader


def _make_db(path):
    con = duckdb.connect(str(path))
    try:
        con.execute('CREATE TABLE main."a" (id INTEGER)')
        con.execute('INSERT INTO main."a" VALUES (1)')
        con.execute('CREATE TABLE main."b" (id INTEGER)')
        con.execute('INSERT INTO main."b" VALUES (5)')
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


def test_failed_conversion_leaves_every_table_unchanged(tmp_path):
    path = tmp_path / "target.duckdb"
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
        a_rows = con.execute('SELECT id FROM main."a" ORDER BY id').fetchall()
        b_rows = con.execute('SELECT id FROM main."b" ORDER BY id').fetchall()
        prov = con.execute(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_name = ?",
            [record_loader.PROVENANCE_TABLE],
        ).fetchone()[0]
    finally:
        con.close()

    assert a_rows == [(1,)]
    assert b_rows == [(5,)]
    assert prov == 0
    assert record_loader.PROVENANCE_TABLE == "factpull_provenance"


def test_unreachable_duckdb_path_raises_load_error(tmp_path):
    path = tmp_path / "does-not-exist" / "nested" / "target.duckdb"
    assert not path.parent.exists()

    batches = [_batch("a", [["1"]])]

    with pytest.raises(record_loader.LoadError):
        record_loader.load("duckdb", str(path), "", "main", batches)