# hotdocs-criterion: sha256:6950344822570b42b76ece76a6e8d139268a94263cd7cc5e86d72256ecebe5ac
"""AC-LOAD-003: a failing DuckDB load raises LoadError and leaves every table as it was."""

import os

import duckdb
import pytest

import record_loader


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


def _read(path, sql):
    con = duckdb.connect(path)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_ac_load_003_failure_leaves_tables_unchanged(tmp_path):
    path = str(tmp_path / "build.duckdb")
    _make_database(path)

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

    customers = _read(
        path, 'SELECT "customer_id", "email" FROM "main"."customers"'
    )
    assert customers == [(1, "a@x.io")]

    provenance_count = _read(
        path, 'SELECT count(*) FROM "main"."factpull_provenance"'
    )
    assert provenance_count == [(1,)]

    provenance = _read(
        path,
        'SELECT "entity", "entity_key", "field", "source_id", "location", '
        '"quote", "confidence" FROM "main"."factpull_provenance"',
    )
    assert provenance == [
        (
            "customers",
            "1",
            "email",
            "sources/customers.csv",
            "row 1, column Email",
            "a@x.io",
            1.0,
        )
    ]