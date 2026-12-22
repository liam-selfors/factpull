# hotdocs-criterion: sha256:6bd697998a9eb97566422e04ae9b83ef270647ddc8d53892c3350bfeb72938e9
"""AC-LOAD-002: load into DuckDB replaces entity rows and provenance rows."""

import duckdb

import record_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_load_002_duckdb_load_replaces_rows_and_provenance(tmp_path):
    db_path = str(tmp_path / "build.duckdb")

    con = duckdb.connect(db_path)
    try:
        con.execute(
            'CREATE TABLE main.customers (customer_id INTEGER, email VARCHAR)'
        )
        con.execute("INSERT INTO main.customers VALUES (9, 'old@x.io')")
    finally:
        con.close()

    provenance_row = record_loader.ProvenanceRow(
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
        provenance=[provenance_row],
    )

    result = record_loader.load("duckdb", db_path, "", "main", [batch])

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
    entity, entity_key, field_name, confidence = provenance[0]
    assert entity == "customers"
    assert entity_key == "1"
    assert field_name == "email"
    assert confidence == 1.0