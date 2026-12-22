# hotdocs-criterion: sha256:717c2d92364ccbebe5538ce7eca516d4bdf2f2f58298ee11919a7cb57ec9bd11
import os

import pytest

import record_loader

duckdb = pytest.importorskip("duckdb")


def _make_db(path):
    con = duckdb.connect(path)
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
    path = str(tmp_path / "build.duckdb")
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


def test_duckdb_path_in_missing_directory_raises_load_error(tmp_path):
    missing_dir = tmp_path / "does" / "not" / "exist"
    assert not os.path.exists(str(missing_dir))
    path = str(missing_dir / "build.duckdb")

    with pytest.raises(record_loader.LoadError):
        record_loader.load("duckdb", path, "", "main", [_batch("a", [["2"]])])