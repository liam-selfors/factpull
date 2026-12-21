# hotdocs-criterion: sha256:363aeba9184bfc356156ccc437cdae7bd34314a441738c0f1f0df581640326a6
import duckdb

import record_loader


def _prov(key, field, quote):
    return record_loader.ProvenanceRow(
        entity="a",
        entity_key=key,
        field=field,
        source_id="sources/a.csv",
        location="row " + key + ", column id",
        quote=quote,
        confidence=1.0,
    )


def _setup_db(path):
    con = duckdb.connect(path)
    try:
        con.execute("CREATE TABLE main.a (id INTEGER)")
        con.execute("CREATE TABLE main.b (id INTEGER, flag BOOLEAN)")
    finally:
        con.close()


def test_ac_load_005_duckdb_replaces_rows_and_creates_provenance(tmp_path):
    path = str(tmp_path / "build.duckdb")
    _setup_db(path)

    con = duckdb.connect(path)
    try:
        exists = con.execute(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_schema = 'main' AND table_name = 'factpull_provenance'"
        ).fetchone()[0]
    finally:
        con.close()
    assert exists == 0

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

    con = duckdb.connect(path)
    try:
        columns = [
            r[0]
            for r in con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'main' AND table_name = 'factpull_provenance' "
                "ORDER BY ordinal_position"
            ).fetchall()
        ]
        assert columns == [
            "entity",
            "entity_key",
            "field",
            "source_id",
            "location",
            "quote",
            "confidence",
        ]
        prov_count = con.execute(
            'SELECT count(*) FROM "main"."factpull_provenance"'
        ).fetchone()[0]
        assert prov_count == 2
        a_rows = sorted(con.execute('SELECT id FROM "main"."a"').fetchall())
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
        provenance=[_prov("9", "id", "9")],
    )
    record_loader.load("duckdb", path, "", "main", [batch_a2])

    con = duckdb.connect(path)
    try:
        a_rows = con.execute('SELECT id FROM "main"."a"').fetchall()
        assert a_rows == [(9,)]
        prov_count = con.execute(
            'SELECT count(*) FROM "main"."factpull_provenance"'
        ).fetchone()[0]
        assert prov_count == 1
    finally:
        con.close()