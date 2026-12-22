# hotdocs-criterion: sha256:2d147aa86ed5582476c964d37e865da56f05fa55cecfe3af3aa8cd64fe78307e
"""AC-LOAD-005: load into DuckDB replaces entity rows and provenance rows,
creating factpull_provenance with the interface's columns when absent."""

import duckdb

import record_loader


EXPECTED_PROVENANCE_COLUMNS = [
    "entity",
    "entity_key",
    "field",
    "source_id",
    "location",
    "quote",
    "confidence",
]


def _make_db(path):
    con = duckdb.connect(path)
    try:
        con.execute('CREATE TABLE main.a (id INTEGER)')
        con.execute('CREATE TABLE main.b (id INTEGER, flag BOOLEAN)')
    finally:
        con.close()


def _prov(key, quote):
    return record_loader.ProvenanceRow(
        entity="a",
        entity_key=key,
        field="id",
        source_id="sources/a.csv",
        location="row " + key + ", column id",
        quote=quote,
        confidence=1.0,
    )


def _table_names(con):
    rows = con.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'main'"
    ).fetchall()
    return {r[0] for r in rows}


def _provenance_columns(con):
    rows = con.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'main' AND table_name = 'factpull_provenance' "
        "ORDER BY ordinal_position"
    ).fetchall()
    return [r[0] for r in rows]


def test_ac_load_005_load_replaces_rows_and_creates_provenance(tmp_path):
    path = str(tmp_path / "build.duckdb")
    _make_db(path)

    con = duckdb.connect(path)
    try:
        assert "factpull_provenance" not in _table_names(con)
    finally:
        con.close()

    batch_a = record_loader.RowBatch(
        entity="a",
        columns=["id"],
        types=["integer"],
        rows=[["1"], ["2"], ["3"]],
        provenance=[_prov("1", "1"), _prov("2", "2")],
    )
    batch_b = record_loader.RowBatch(
        entity="b",
        columns=["id", "flag"],
        types=["integer", "boolean"],
        rows=[],
        provenance=[],
    )

    result = record_loader.load(
        "duckdb", path, "", "main", [batch_a, batch_b], repo_root=str(tmp_path)
    )
    assert dict(result) == {"a": 3, "b": 0, "factpull_provenance": 2}

    con = duckdb.connect(path)
    try:
        assert "factpull_provenance" in _table_names(con)
        assert _provenance_columns(con) == EXPECTED_PROVENANCE_COLUMNS
        count = con.execute(
            'SELECT count(*) FROM main."factpull_provenance"'
        ).fetchone()[0]
        assert count == 2
        assert sorted(con.execute('SELECT id FROM main.a').fetchall()) == [
            (1,),
            (2,),
            (3,),
        ]
        assert con.execute('SELECT count(*) FROM main.b').fetchone()[0] == 0
    finally:
        con.close()

    batch_a2 = record_loader.RowBatch(
        entity="a",
        columns=["id"],
        types=["integer"],
        rows=[["9"]],
        provenance=[_prov("9", "9")],
    )
    record_loader.load(
        "duckdb", path, "", "main", [batch_a2], repo_root=str(tmp_path)
    )

    con = duckdb.connect(path)
    try:
        assert con.execute('SELECT id FROM main.a').fetchall() == [(9,)]
        count = con.execute(
            'SELECT count(*) FROM main."factpull_provenance"'
        ).fetchone()[0]
        assert count == 1
    finally:
        con.close()