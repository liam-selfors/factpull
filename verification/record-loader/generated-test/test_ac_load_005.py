# hotdocs-criterion: sha256:c3b379369a4ee052d9878cca84bff3358ff2d8498e3022ce037d4e9d60843199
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


def _make_db(path):
    con = duckdb.connect(path)
    try:
        con.execute('CREATE TABLE main.a (id INTEGER)')
        con.execute('CREATE TABLE main.b (id INTEGER, flag BOOLEAN)')
    finally:
        con.close()


def _table_exists(con, schema, table):
    n = con.execute(
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema = ? AND table_name = ?",
        [schema, table],
    ).fetchone()[0]
    return n > 0


def _column_names(con, schema, table):
    rows = con.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = ? AND table_name = ? ORDER BY ordinal_position",
        [schema, table],
    ).fetchall()
    return [r[0] for r in rows]


def test_ac_load_005_replaces_entities_and_provenance(tmp_path):
    path = str(tmp_path / "warehouse.duckdb")
    _make_db(path)

    con = duckdb.connect(path)
    try:
        assert not _table_exists(con, "main", "factpull_provenance")
    finally:
        con.close()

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

    con = duckdb.connect(path)
    try:
        assert _table_exists(con, "main", "factpull_provenance")
        assert _column_names(con, "main", "factpull_provenance") == [
            "entity",
            "entity_key",
            "field",
            "source_id",
            "location",
            "quote",
            "confidence",
        ]
        n_prov = con.execute(
            'SELECT count(*) FROM "main"."factpull_provenance"'
        ).fetchone()[0]
        assert n_prov == 2
        a_rows = con.execute('SELECT id FROM "main"."a" ORDER BY id').fetchall()
        assert a_rows == [(1,), (2,), (3,)]
        b_count = con.execute('SELECT count(*) FROM "main"."b"').fetchone()[0]
        assert b_count == 0
    finally:
        con.close()

    batch_a2 = record_loader.RowBatch(
        entity="a",
        columns=["id"],
        types=["integer"],
        rows=[["9"]],
        provenance=[_prov("a", "9", "id", "9", 1.0)],
    )
    record_loader.load("duckdb", path, "", "main", [batch_a2])

    con = duckdb.connect(path)
    try:
        a_rows = con.execute('SELECT id FROM "main"."a"').fetchall()
        assert a_rows == [(9,)]
        n_prov = con.execute(
            'SELECT count(*) FROM "main"."factpull_provenance"'
        ).fetchone()[0]
        assert n_prov == 1
    finally:
        con.close()