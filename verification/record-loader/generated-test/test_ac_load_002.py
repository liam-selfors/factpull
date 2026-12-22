# hotdocs-criterion: sha256:c57b282a6d2d6bc9db021337d12f793cefcdc3d9e57332e522829dd1832f221c
import os

import duckdb

import record_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_load_002_replaces_entity_and_provenance_rows(tmp_path):
    path = str(tmp_path / "warehouse.duckdb")
    con = duckdb.connect(path)
    try:
        con.execute('CREATE TABLE main.customers (customer_id INTEGER, email VARCHAR)')
        con.execute("INSERT INTO main.customers VALUES (9, 'old@x.io')")
    finally:
        con.close()

    prov = record_loader.ProvenanceRow(
        entity="customers",
        entity_key="1",
        field="email",
        source_id="sources/customers.csv",
        location="row 1, column Email",
        quote="a@x.io",
        confidence=1.0,
    )
    batch = record_loader.RowBatch(
        entity="customers",
        columns=["customer_id", "email"],
        types=["integer", "string(16)"],
        rows=[["1", "a@x.io"], ["2", None]],
        provenance=[prov],
    )

    result = record_loader.load("duckdb", path, "", "main", [batch])

    assert dict(result) == {"customers": 2, "factpull_provenance": 1}

    con = duckdb.connect(path)
    try:
        rows = con.execute(
            'SELECT customer_id, email FROM main.customers ORDER BY customer_id'
        ).fetchall()
        assert rows == [(1, "a@x.io"), (2, None)]

        prov_rows = con.execute(
            'SELECT entity, entity_key, field, confidence FROM main.factpull_provenance'
        ).fetchall()
        assert len(prov_rows) == 1
        entity, entity_key, fld, confidence = prov_rows[0]
        assert entity == "customers"
        assert entity_key == "1"
        assert fld == "email"
        assert float(confidence) == 1.0
    finally:
        con.close()