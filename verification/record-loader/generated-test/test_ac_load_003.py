# hotdocs-criterion: sha256:eb74bba58a9ef1d8af44d7f891f2a602cfa264c66371eb1029eae95fbaa94ab0
import duckdb
import pytest

import record_loader


def _setup_db(path):
    con = duckdb.connect(path)
    try:
        con.execute('CREATE TABLE main.customers (customer_id INTEGER, email VARCHAR)')
        con.execute("INSERT INTO main.customers VALUES (1, 'a@x.io')")
        con.execute(
            'CREATE TABLE main.factpull_provenance ('
            'entity VARCHAR, entity_key VARCHAR, field VARCHAR, source_id VARCHAR, '
            'location VARCHAR, quote VARCHAR, confidence DOUBLE)'
        )
        con.execute(
            'INSERT INTO main.factpull_provenance VALUES (?, ?, ?, ?, ?, ?, ?)',
            ["customers", "1", "email", "sources/customers.csv",
             "row 1, column Email", "a@x.io", 1.0],
        )
    finally:
        con.close()


def _read(path):
    con = duckdb.connect(path)
    try:
        customers = con.execute(
            'SELECT customer_id, email FROM main.customers ORDER BY customer_id'
        ).fetchall()
        provenance = con.execute(
            'SELECT entity, entity_key, field, source_id, location, quote, confidence '
            'FROM main.factpull_provenance'
        ).fetchall()
    finally:
        con.close()
    return customers, provenance


def test_ac_load_003_failure_leaves_tables_unchanged(tmp_path):
    path = str(tmp_path / "target.duckdb")
    _setup_db(path)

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
        record_loader.load("duckdb", path, "", "main", batches)

    customers, provenance = _read(path)
    assert customers == [(1, "a@x.io")]
    assert len(provenance) == 1
    assert provenance[0] == (
        "customers", "1", "email", "sources/customers.csv",
        "row 1, column Email", "a@x.io", 1.0,
    )