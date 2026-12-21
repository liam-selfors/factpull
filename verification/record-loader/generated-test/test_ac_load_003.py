# hotdocs-criterion: sha256:c64e3eb1b40e966a3efa6a501956b9c8f9fbe81df26686fef5b3a876c611e64f
"""AC-LOAD-003: a failing load raises LoadError and leaves every table unchanged."""

import os

import duckdb
import pytest

import record_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_database(path):
    con = duckdb.connect(path)
    try:
        con.execute(
            'CREATE TABLE "main"."customers" ("customer_id" INTEGER, "email" VARCHAR)'
        )
        con.execute(
            'INSERT INTO "main"."customers" VALUES (?, ?)', [1, "a@x.io"]
        )
        con.execute(
            'CREATE TABLE "main"."factpull_provenance" ('
            '"entity" VARCHAR, "entity_key" VARCHAR, "field" VARCHAR, '
            '"source_id" VARCHAR, "location" VARCHAR, "quote" VARCHAR, '
            '"confidence" DOUBLE)'
        )
        con.execute(
            'INSERT INTO "main"."factpull_provenance" VALUES (?, ?, ?, ?, ?, ?, ?)',
            [
                "customers",
                "1",
                "email",
                "sources/customers.csv",
                "row 1, column Email",
                "a@x.io",
                1.0,
            ],
        )
    finally:
        con.close()


def _read_rows(path, sql):
    con = duckdb.connect(path)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_ac_load_003_failure_rolls_back_every_table(tmp_path):
    db_path = os.path.join(str(tmp_path), "target.duckdb")
    _make_database(db_path)

    customers_batch = record_loader.RowBatch(
        entity="customers",
        columns=["customer_id", "email"],
        types=["integer", "string(16)"],
        rows=[["3", "c@x.io"]],
        provenance=[
            record_loader.ProvenanceRow(
                entity="customers",
                entity_key="3",
                field="email",
                source_id="sources/customers.csv",
                location="row 1, column Email",
                quote="c@x.io",
                confidence=1.0,
            )
        ],
    )
    orders_batch = record_loader.RowBatch(
        entity="orders",
        columns=["order_id"],
        types=["integer"],
        rows=[["1"]],
        provenance=[],
    )

    with pytest.raises(record_loader.LoadError):
        record_loader.load(
            "duckdb",
            db_path,
            "",
            "main",
            [customers_batch, orders_batch],
            repo_root=str(tmp_path),
        )

    customers = _read_rows(
        db_path, 'SELECT "customer_id", "email" FROM "main"."customers"'
    )
    assert customers == [(1, "a@x.io")]

    provenance = _read_rows(
        db_path, 'SELECT * FROM "main"."factpull_provenance"'
    )
    assert len(provenance) == 1