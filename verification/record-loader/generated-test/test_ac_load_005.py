# hotdocs-criterion: sha256:d41aaf0d606cbdede0fd6d853e45ea0a3c5e702296cad514ab983204b1d4d0ef
import duckdb

import record_loader


def _prov(entity, key, field, quote, confidence):
    return record_loader.ProvenanceRow(
        entity=entity,
        entity_key=key,
        field=field,
        source_id="sources/a.csv",
        location="row " + key + ", column id",
        quote=quote,
        confidence=confidence,
    )


def _setup_db(path):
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


def test_ac_load_005_creates_and_replaces_provenance(tmp_path):
    path = str(tmp_path / "warehouse.duckdb")
    _setup_db(path)

    tables_before = _query(
        path,
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'main' AND table_name = 'factpull_provenance'",
    )
    assert tables_before == []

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

    result = record_loader.load("duckdb", path, "", "main", [batch_a, batch_b])
    assert dict(result) == {"a": 3, "b": 0, "factpull_provenance": 2}

    cols = _query(
        path,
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
    assert _query(path, 'SELECT count(*) FROM main."factpull_provenance"') == [(2,)]
    assert _query(path, 'SELECT "id" FROM main."a" ORDER BY "id"') == [(1,), (2,), (3,)]
    assert _query(path, 'SELECT count(*) FROM main."b"') == [(0,)]

    batch_a2 = record_loader.RowBatch(
        entity="a",
        columns=["id"],
        types=["integer"],
        rows=[["9"]],
        provenance=[_prov("a", "9", "id", "9", 1.0)],
    )
    record_loader.load("duckdb", path, "", "main", [batch_a2])

    assert _query(path, 'SELECT "id" FROM main."a"') == [(9,)]
    assert _query(path, 'SELECT count(*) FROM main."factpull_provenance"') == [(1,)]