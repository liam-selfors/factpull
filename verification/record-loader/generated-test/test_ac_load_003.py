# hotdocs-criterion: sha256:83810752be124e14a248c94ede1e0982d1258e9609ed875444b35acba857231e
import os

import duckdb
import pytest

import record_loader


def _setup_database(path):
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
            "INSERT INTO main.factpull_provenance VALUES "
            "('customers', '1', 'email', 'sources/customers.csv', "
            "'row 1, column Email', 'a@x.io', 1.0)"
        )
    finally:
        con.close()


def test_ac_load_003_failed_load_leaves_every_table_unchanged(tmp_path):
    path = str(tmp_path / "build.duckdb")
    _setup_database(path)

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

    assert os.path.exists(path)
    con = duckdb.connect(path)
    try:
        customers = con.execute(
            "SELECT customer_id, email FROM main.customers ORDER BY customer_id"
        ).fetchall()
        provenance_count = con.execute(
            "SELECT count(*) FROM main.factpull_provenance"
        ).fetchone()[0]
    finally:
        con.close()

    assert customers == [(1, "a@x.io")]
    assert provenance_count == 1