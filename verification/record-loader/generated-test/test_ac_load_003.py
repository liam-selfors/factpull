# hotdocs-criterion: sha256:9f01030bd461fd7e19122f9a26e49353b665953a420fe01a4dc3d79b7b7899bf
import duckdb
import pytest

import record_loader


def _make_db(path):
    con = duckdb.connect(str(path))
    try:
        con.execute('CREATE TABLE main."customers" ("customer_id" INTEGER, "email" VARCHAR)')
        con.execute('INSERT INTO main."customers" VALUES (1, \'a@x.io\')')
        con.execute(
            'CREATE TABLE main."factpull_provenance" ('
            '"entity" VARCHAR, "entity_key" VARCHAR, "field" VARCHAR, '
            '"source_id" VARCHAR, "location" VARCHAR, "quote" VARCHAR, '
            '"confidence" DOUBLE)'
        )
        con.execute(
            'INSERT INTO main."factpull_provenance" VALUES '
            "('customers', '1', 'email', 'sources/customers.csv', "
            "'row 1, column Email', 'a@x.io', 1.0)"
        )
    finally:
        con.close()


def test_ac_load_003_failure_leaves_tables_unchanged(tmp_path):
    db_path = tmp_path / "target.duckdb"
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
        record_loader.load("duckdb", str(db_path), "", "main", batches)

    con = duckdb.connect(str(db_path))
    try:
        customers = con.execute(
            'SELECT "customer_id", "email" FROM main."customers" ORDER BY "customer_id"'
        ).fetchall()
        assert customers == [(1, "a@x.io")]

        prov_count = con.execute(
            'SELECT count(*) FROM main."factpull_provenance"'
        ).fetchone()[0]
        assert prov_count == 1
    finally:
        con.close()