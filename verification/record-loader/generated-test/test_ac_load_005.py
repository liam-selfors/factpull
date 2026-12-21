# hotdocs-criterion: sha256:a80b48169be0707eedf2fb2a3ce4a94dda1f58df254e29dfd1aa9a9276715a95
import duckdb

import record_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _prov(entity_key, field_name, quote):
    return record_loader.ProvenanceRow(
        entity="a",
        entity_key=entity_key,
        field=field_name,
        source_id="sources/a.csv",
        location="row " + entity_key + ", column id",
        quote=quote,
        confidence=1.0,
    )


def _make_db(path):
    con = duckdb.connect(path)
    try:
        con.execute('CREATE TABLE main.a (id INTEGER)')
        con.execute('CREATE TABLE main.b (id INTEGER, flag BOOLEAN)')
    finally:
        con.close()


def _query(path, sql):
    con = duckdb.connect(path)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_ac_load_005_replaces_rows_and_creates_provenance_table(tmp_path):
    path = str(tmp_path / "target.duckdb")
    _make_db(path)

    # Precondition: no provenance table exists yet.
    existing = _query(
        path,
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'main' AND table_name = 'factpull_provenance'",
    )
    assert existing == []

    batch_a = record_loader.RowBatch(
        entity="a",
        columns=["id"],
        types=["integer"],
        rows=[["1"], ["2"], ["3"]],
        provenance=[_prov("1", "id", "1"), _prov("2", "id", "2")],
    )
    batch_b = record_loader.RowBatch(
        entity="b",
        columns=["id", "flag"],
        types=["integer", "boolean"],
        rows=[],
        provenance=[],
    )

    result = record_loader.load("duckdb", path, "", "main", [batch_a, batch_b])

    assert dict(result) == {"a": 3, "b": 0, "factpull_provenance": 2}

    columns = _query(
        path,
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'main' AND table_name = 'factpull_provenance' "
        "ORDER BY ordinal_position",
    )
    assert [c[0] for c in columns] == [
        "entity",
        "entity_key",
        "field",
        "source_id",
        "location",
        "quote",
        "confidence",
    ]

    prov_count = _query(path, 'SELECT count(*) FROM main."factpull_provenance"')
    assert prov_count == [(2,)]

    a_rows = _query(path, 'SELECT id FROM main."a" ORDER BY id')
    assert a_rows == [(1,), (2,), (3,)]
    b_rows = _query(path, 'SELECT count(*) FROM main."b"')
    assert b_rows == [(0,)]

    # Second load: only batch "a", one row and one provenance row.
    batch_a2 = record_loader.RowBatch(
        entity="a",
        columns=["id"],
        types=["integer"],
        rows=[["9"]],
        provenance=[_prov("9", "id", "9")],
    )

    record_loader.load("duckdb", path, "", "main", [batch_a2])

    a_rows = _query(path, 'SELECT id FROM main."a"')
    assert a_rows == [(9,)]

    prov_count = _query(path, 'SELECT count(*) FROM main."factpull_provenance"')
    assert prov_count == [(1,)]