# hotdocs-criterion: sha256:2aec31de604b7fb5bb42d6ceb07fed669cb6f2f02f16fd3fbab00c0829c52a4b
"""AC-LOAD-003: a failing load raises LoadError and leaves every table as it was.

Covers: R-LOAD-003
"""

import duckdb
import pytest

import record_loader


ORIGINAL_PROVENANCE = (
    "customers",
    "1",
    "email",
    "sources/customers.csv",
    "row 1, column Email",
    "a@x.io",
    1.0,
)


def _make_database(path):
    con = duckdb.connect(path)
    try:
        con.execute(
            'CREATE TABLE main.customers (customer_id INTEGER, email VARCHAR)'
        )
        con.execute("INSERT INTO main.customers VALUES (1, 'a@x.io')")
        con.execute(
            "CREATE TABLE main.factpull_provenance ("
            "entity VARCHAR, entity_key VARCHAR, field VARCHAR, "
            "source_id VARCHAR, location VARCHAR, quote VARCHAR, "
            "confidence DOUBLE)"
        )
        con.execute(
            "INSERT INTO main.factpull_provenance VALUES (?, ?, ?, ?, ?, ?, ?)",
            list(ORIGINAL_PROVENANCE),
        )
    finally:
        con.close()


def test_ac_load_003_failure_leaves_tables_unchanged(tmp_path):
    db_path = str(tmp_path / "build.duckdb")
    _make_database(db_path)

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

    con = duckdb.connect(db_path)
    try:
        customers = con.execute(
            "SELECT customer_id, email FROM main.customers ORDER BY customer_id"
        ).fetchall()
        provenance = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, "
            "confidence FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert customers == [(1, "a@x.io")]
    assert len(provenance) == 1
    assert tuple(provenance[0]) == ORIGINAL_PROVENANCE