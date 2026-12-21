# hotdocs-criterion: sha256:1da0949022d59f9e1c6df74e05f94d8a56f7faa7032ea04b8548c70cbd402159
"""AC-LOAD-002: load replaces entity rows and provenance rows in DuckDB."""

import duckdb

import record_loader


def test_ac_load_002_duckdb_replaces_rows_and_provenance(tmp_path):
    db_path = str(tmp_path / "warehouse.duckdb")

    con = duckdb.connect(db_path)
    try:
        con.execute(
            'CREATE TABLE "main"."customers" ("customer_id" INTEGER, "email" VARCHAR)'
        )
        con.execute(
            'INSERT INTO "main"."customers" VALUES (9, \'old@x.io\')'
        )
    finally:
        con.close()

    provenance = record_loader.ProvenanceRow(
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
        provenance=[provenance],
    )

    result = record_loader.load("duckdb", db_path, "", "main", [batch])

    assert dict(result) == {"customers": 2, "factpull_provenance": 1}

    con = duckdb.connect(db_path)
    try:
        customers = con.execute(
            'SELECT "customer_id", "email" FROM "main"."customers" '
            'ORDER BY "customer_id"'
        ).fetchall()
        prov_rows = con.execute(
            'SELECT "entity", "entity_key", "field", "confidence" '
            'FROM "main"."factpull_provenance"'
        ).fetchall()
    finally:
        con.close()

    assert customers == [(1, "a@x.io"), (2, None)]

    assert len(prov_rows) == 1
    entity, entity_key, field_name, confidence = prov_rows[0]
    assert entity == "customers"
    assert entity_key == "1"
    assert field_name == "email"
    assert confidence == 1.0