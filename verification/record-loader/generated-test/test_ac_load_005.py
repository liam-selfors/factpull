# hotdocs-criterion: sha256:604d4e1bf03a79201278fb0a9924aa78aba471364c6890036d7c6fc4063d9395
"""AC-LOAD-005: load into DuckDB creates factpull_provenance when missing,
replaces entity and provenance rows, and returns per-table row counts."""

import pytest

import record_loader

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _prov(entity, key, fld, quote):
    return record_loader.ProvenanceRow(
        entity=entity,
        entity_key=key,
        field=fld,
        source_id="sources/a.csv",
        location="row " + key + ", column id",
        quote=quote,
        confidence=1.0,
    )


def _setup_db(path):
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


def _provenance_exists(path):
    rows = _query(
        path,
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema = 'main' AND table_name = 'factpull_provenance'",
    )
    return rows[0][0] == 1


def test_ac_load_005_creates_provenance_and_replaces_rows(tmp_path):
    path = str(tmp_path / "build.duckdb")
    _setup_db(path)
    assert not _provenance_exists(path)

    batches = [
        record_loader.RowBatch(
            entity="a",
            columns=["id"],
            types=["integer"],
            rows=[["1"], ["2"], ["3"]],
            provenance=[
                _prov("a", "1", "id", "1"),
                _prov("a", "2", "id", "2"),
            ],
        ),
        record_loader.RowBatch(
            entity="b",
            columns=["id", "flag"],
            types=["integer", "boolean"],
            rows=[],
            provenance=[],
        ),
    ]

    result = record_loader.load("duckdb", path, "", "main", batches, repo_root=str(tmp_path))

    assert dict(result) == {"a": 3, "b": 0, "factpull_provenance": 2}

    assert _provenance_exists(path)
    columns = [
        r[0]
        for r in _query(
            path,
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'main' AND table_name = 'factpull_provenance' "
            "ORDER BY ordinal_position",
        )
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
    assert _query(path, 'SELECT count(*) FROM main."factpull_provenance"')[0][0] == 2
    assert sorted(r[0] for r in _query(path, 'SELECT id FROM main."a"')) == [1, 2, 3]
    assert _query(path, 'SELECT count(*) FROM main."b"')[0][0] == 0

    # Second load: only batch "a" with one row and one provenance row.
    second = [
        record_loader.RowBatch(
            entity="a",
            columns=["id"],
            types=["integer"],
            rows=[["9"]],
            provenance=[_prov("a", "9", "id", "9")],
        ),
    ]
    record_loader.load("duckdb", path, "", "main", second, repo_root=str(tmp_path))

    assert _query(path, 'SELECT id FROM main."a"') == [(9,)]
    assert _query(path, 'SELECT count(*) FROM main."factpull_provenance"')[0][0] == 1