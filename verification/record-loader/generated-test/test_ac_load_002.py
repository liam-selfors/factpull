# hotdocs-criterion: sha256:722b899b48f8498e17ff72f47733c7c189624166c546b12a9d9046b84031cd68
"""AC-LOAD-002: load replaces entity rows and provenance rows in DuckDB.

Covers: R-LOAD-002
"""

import os

import pytest

import record_loader

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_db(path):
    con = duckdb.connect(path)
    try:
        con.execute(
            'CREATE TABLE main.customers (customer_id INTEGER, email VARCHAR)'
        )
        con.execute("INSERT INTO main.customers VALUES (9, 'old@x.io')")
    finally:
        con.close()


def test_ac_load_002_duckdb_replaces_rows_and_provenance(tmp_path):
    db_path = str(tmp_path / "target.duckdb")
    _make_db(db_path)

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

    cwd = os.getcwd()
    os.chdir(str(tmp_path))
    try:
        result = record_loader.load(
            "duckdb", db_path, "", "main", [batch], repo_root=str(tmp_path)
        )
    finally:
        os.chdir(cwd)

    assert dict(result) == {"customers": 2, "factpull_provenance": 1}

    con = duckdb.connect(db_path)
    try:
        customers = con.execute(
            'SELECT customer_id, email FROM main.customers ORDER BY customer_id'
        ).fetchall()
        provenance = con.execute(
            'SELECT entity, entity_key, field, confidence '
            'FROM main."factpull_provenance"'
        ).fetchall()
    finally:
        con.close()

    assert customers == [(1, "a@x.io"), (2, None)]

    assert len(provenance) == 1
    entity, entity_key, fld, confidence = provenance[0]
    assert entity == "customers"
    assert entity_key == "1"
    assert fld == "email"
    assert confidence == 1.0