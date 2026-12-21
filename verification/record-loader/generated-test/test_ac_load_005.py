# hotdocs-criterion: sha256:2e583b8c2f552b8fbc50664373d8b35d5583d1ccfd0c385117848ca8d5668206
import duckdb

import record_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _prov(entity, key, fld, quote):
    return record_loader.ProvenanceRow(
        entity=entity,
        entity_key=key,
        field=fld,
        source_id="sources/a.csv",
        location="row 1, column id",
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


def test_ac_load_005_replaces_rows_and_creates_provenance(tmp_path):
    path = str(tmp_path / "db.duckdb")
    _make_db(path)

    batch_a = record_loader.RowBatch(
        entity="a",
        columns=["id"],
        types=["integer"],
        rows=[["1"], ["2"], ["3"]],
        provenance=[_prov("a", "1", "id", "1"), _prov("a", "2", "id", "2")],
    )
    batch_b = record_loader.RowBatch(
        entity="b",
        columns=["id", "flag"],
        types=["integer", "boolean"],
        rows=[],
        provenance=[],
    )

    result = record_loader.load("duckdb", path, "", "main", [batch_a, batch_b])

    assert field(result, "a") == 3
    assert field(result, "b") == 0
    assert field(result, "factpull_provenance") == 2
    assert dict(result) == {"a": 3, "b": 0, "factpull_provenance": 2}

    con = duckdb.connect(path)
    try:
        cols = [
            r[0]
            for r in con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'main' AND table_name = 'factpull_provenance' "
                "ORDER BY ordinal_position"
            ).fetchall()
        ]
        assert cols == [
            "entity",
            "entity_key",
            "field",
            "source_id",
            "location",
            "quote",
            "confidence",
        ]
        assert con.execute(
            'SELECT count(*) FROM main."factpull_provenance"'
        ).fetchone()[0] == 2
        assert sorted(r[0] for r in con.execute("SELECT id FROM main.a").fetchall()) == [1, 2, 3]
        assert con.execute("SELECT count(*) FROM main.b").fetchone()[0] == 0
    finally:
        con.close()

    batch_a2 = record_loader.RowBatch(
        entity="a",
        columns=["id"],
        types=["integer"],
        rows=[["9"]],
        provenance=[_prov("a", "9", "id", "9")],
    )
    record_loader.load("duckdb", path, "", "main", [batch_a2])

    con = duckdb.connect(path)
    try:
        assert con.execute("SELECT id FROM main.a").fetchall() == [(9,)]
        assert con.execute(
            'SELECT count(*) FROM main."factpull_provenance"'
        ).fetchone()[0] == 1
    finally:
        con.close()