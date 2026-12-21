# hotdocs-criterion: sha256:ece05dbf42f8f9a88897266f3bb492f73640528bea7ce9bdde2628528be1a14c
import os

import duckdb
import pytest

import record_loader


PROVENANCE_ROW = (
    "customers",
    "1",
    "email",
    "sources/customers.csv",
    "row 1, column Email",
    "a@x.io",
    1.0,
)


def _make_db(path):
    con = duckdb.connect(path)
    try:
        con.execute(
            'CREATE TABLE main.customers (customer_id INTEGER, email VARCHAR)'
        )
        con.execute("INSERT INTO main.customers VALUES (1, 'a@x.io')")
        con.execute(
            'CREATE TABLE main.factpull_provenance ('
            'entity VARCHAR, entity_key VARCHAR, field VARCHAR, '
            'source_id VARCHAR, location VARCHAR, quote VARCHAR, '
            'confidence DOUBLE)'
        )
        con.execute(
            "INSERT INTO main.factpull_provenance VALUES (?, ?, ?, ?, ?, ?, ?)",
            list(PROVENANCE_ROW),
        )
    finally:
        con.close()


def test_ac_load_003_failure_leaves_tables_unchanged(tmp_path):
    db_path = str(tmp_path / "target.duckdb")
    _make_db(db_path)

    batches = [
        record_loader.RowBatch(
            entity="customers",
            columns=["customer_id", "email"],
            types=["integer", "string(16)"],
            rows=[["3", "c@x.io"]],
            provenance=[],
        ),
        record_loader.RowBatch(
            entity="orders",
            columns=["order_id"],
            types=["integer"],
            rows=[["1"]],
            provenance=[],
        ),
    ]

    with pytest.raises(record_loader.LoadError):
        record_loader.load("duckdb", db_path, "", "main", batches)

    assert os.path.exists(db_path)
    con = duckdb.connect(db_path)
    try:
        customers = con.execute(
            'SELECT customer_id, email FROM main.customers'
        ).fetchall()
        assert customers == [(1, "a@x.io")]

        provenance = con.execute(
            'SELECT entity, entity_key, field, source_id, location, quote, '
            'confidence FROM main.factpull_provenance'
        ).fetchall()
        assert len(provenance) == 1
        assert provenance[0] == PROVENANCE_ROW
    finally:
        con.close()