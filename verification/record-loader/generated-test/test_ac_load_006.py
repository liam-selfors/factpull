# hotdocs-criterion: sha256:02fb66dcf5dc21c06144014ef4c7c838965a9dae6a78082fff1185f9f88b0a07
import duckdb
import pytest

import record_loader


def _make_db(path):
    con = duckdb.connect(str(path))
    try:
        con.execute('CREATE TABLE main."a" ("id" INTEGER)')
        con.execute('INSERT INTO main."a" VALUES (1)')
        con.execute('CREATE TABLE main."b" ("id" INTEGER)')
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
    db_path = tmp_path / "target.duckdb"
    _make_db(db_path)

    batches = [
        _batch("a", [["2"]]),
        _batch("b", [["not a number"]]),
    ]

    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.load("duckdb", str(db_path), "", "main", batches)

    assert "not a number" in str(excinfo.value)

    con = duckdb.connect(str(db_path))
    try:
        a_rows = con.execute('SELECT "id" FROM main."a" ORDER BY "id"').fetchall()
        b_rows = con.execute('SELECT "id" FROM main."b" ORDER BY "id"').fetchall()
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


def test_connect_failure_raises_load_error(tmp_path):
    db_path = tmp_path / "does-not-exist" / "nested" / "target.duckdb"
    assert not db_path.parent.exists()

    batches = [_batch("a", [["2"]])]

    with pytest.raises(record_loader.LoadError):
        record_loader.load("duckdb", str(db_path), "", "main", batches)