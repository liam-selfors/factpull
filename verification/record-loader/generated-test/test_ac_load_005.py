# hotdocs-criterion: sha256:99ce3deba9f5d62c2a7d0a2d2bc2ddb4ee9ec42896cf004cdffa4b2819694587
"""AC-LOAD-005: load replaces entity rows and provenance rows in one transaction,
creating factpull_provenance when missing, and returns per-table row counts."""

import duckdb

import record_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _prov(entity, entity_key, field_name, quote, confidence=1.0):
    return record_loader.ProvenanceRow(
        entity=entity,
        entity_key=entity_key,
        field=field_name,
        source_id="sources/a.csv",
        location="row " + entity_key + ", column id",
        quote=quote,
        confidence=confidence,
    )


def _make_db(path):
    con = duckdb.connect(path)
    try:
        con.execute('CREATE TABLE main."a" ("id" INTEGER)')
        con.execute('CREATE TABLE main."b" ("id" INTEGER, "flag" BOOLEAN)')
    finally:
        con.close()


def _query(path, sql):
    con = duckdb.connect(path)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def _table_exists(path, schema, table):
    rows = _query(
        path,
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema = '" + schema + "' AND table_name = '" + table + "'",
    )
    return rows[0][0] == 1


def test_ac_load_005_load_replaces_rows_and_provenance(tmp_path):
    db_path = str(tmp_path / "target.duckdb")
    _make_db(db_path)
    assert not _table_exists(db_path, "main", "factpull_provenance")

    batch_a = record_loader.RowBatch(
        entity="a",
        columns=["id"],
        types=["integer"],
        rows=[["1"], ["2"], ["3"]],
        provenance=[
            _prov("a", "1", "id", "1", 1.0),
            _prov("a", "2", "id", "2", 0.5),
        ],
    )
    batch_b = record_loader.RowBatch(
        entity="b",
        columns=["id", "flag"],
        types=["integer", "boolean"],
        rows=[],
        provenance=[],
    )

    result = record_loader.load("duckdb", db_path, "", "main", [batch_a, batch_b])

    assert dict(result) == {"a": 3, "b": 0, "factpull_provenance": 2}

    assert _table_exists(db_path, "main", "factpull_provenance")
    cols = _query(
        db_path,
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'main' AND table_name = 'factpull_provenance' "
        "ORDER BY ordinal_position",
    )
    assert [c[0] for c in cols] == [
        "entity",
        "entity_key",
        "field",
        "source_id",
        "location",
        "quote",
        "confidence",
    ]
    prov_count = _query(db_path, 'SELECT count(*) FROM main."factpull_provenance"')
    assert prov_count[0][0] == 2

    a_rows = _query(db_path, 'SELECT "id" FROM main."a" ORDER BY "id"')
    assert a_rows == [(1,), (2,), (3,)]
    b_count = _query(db_path, 'SELECT count(*) FROM main."b"')
    assert b_count[0][0] == 0

    # Second load: only batch "a" with one row and one provenance row.
    batch_a2 = record_loader.RowBatch(
        entity="a",
        columns=["id"],
        types=["integer"],
        rows=[["9"]],
        provenance=[_prov("a", "9", "id", "9", 1.0)],
    )
    record_loader.load("duckdb", db_path, "", "main", [batch_a2])

    a_rows = _query(db_path, 'SELECT "id" FROM main."a"')
    assert a_rows == [(9,)]
    prov_count = _query(db_path, 'SELECT count(*) FROM main."factpull_provenance"')
    assert prov_count[0][0] == 1