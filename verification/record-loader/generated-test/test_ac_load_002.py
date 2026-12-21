# hotdocs-criterion: sha256:fc8cbb14630cca07ccbbe7d19c5a77614574189af1c8363444217eeffee604c9
import duckdb

import record_loader


def test_ac_load_002_load_replaces_entity_rows_and_provenance(tmp_path):
    db_path = str(tmp_path / "target.duckdb")

    con = duckdb.connect(db_path)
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

    result = record_loader.load("duckdb", db_path, "", "main", [batch])

    assert dict(result) == {"customers": 2, "factpull_provenance": 1}

    con = duckdb.connect(db_path)
    try:
        customers = con.execute(
            'SELECT customer_id, email FROM "main"."customers" ORDER BY customer_id'
        ).fetchall()
        assert customers == [(1, "a@x.io"), (2, None)]

        prov_rows = con.execute(
            'SELECT entity, entity_key, field, confidence FROM "main"."factpull_provenance"'
        ).fetchall()
        assert len(prov_rows) == 1
        entity, entity_key, field_name, confidence = prov_rows[0]
        assert entity == "customers"
        assert entity_key == "1"
        assert field_name == "email"
        assert confidence == 1.0
    finally:
        con.close()