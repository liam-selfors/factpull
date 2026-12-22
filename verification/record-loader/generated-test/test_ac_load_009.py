# hotdocs-criterion: sha256:2e751fb855fe6cf2ef125acebeeab73d9ded147833e145f4491c79c1833019c7
"""AC-LOAD-009 (covers R-LOAD-005): a one-pass provenance iterable is iterated
exactly once and streamed, and an error while iterating it raises LoadError
and leaves every table as it was."""

import duckdb
import pytest

import record_loader


def _make_table(path, rows=()):
    con = duckdb.connect(str(path))
    try:
        con.execute('CREATE TABLE main.t (id INTEGER, v VARCHAR)')
        for row in rows:
            con.execute('INSERT INTO main.t VALUES (?, ?)', list(row))
    finally:
        con.close()


def test_generator_provenance_is_iterated_once_and_fully_loaded(tmp_path):
    db_path = tmp_path / "build.duckdb"
    _make_table(db_path)

    n = 50000
    starts = {"count": 0}

    def provenance():
        starts["count"] += 1
        for i in range(1, n + 1):
            yield record_loader.ProvenanceRow(
                entity="t",
                entity_key=str(i),
                field="v",
                source_id="s.csv",
                location="row " + str(i) + ", column v",
                quote="v" + str(i),
                confidence=1.0,
            )

    batch = record_loader.RowBatch(
        entity="t",
        columns=["id", "v"],
        types=["integer", "string(16)"],
        rows=[[str(i), "v" + str(i)] for i in range(1, n + 1)],
        provenance=provenance(),
    )

    result = record_loader.load("duckdb", str(db_path), "", "main", [batch])

    assert dict(result) == {"t": n, "factpull_provenance": n}
    assert starts["count"] == 1

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        total = con.execute(
            'SELECT count(*) FROM main."factpull_provenance"'
        ).fetchone()[0]
        assert total == n
        matches = con.execute(
            'SELECT count(*) FROM main."factpull_provenance" '
            "WHERE entity_key = '777' AND quote = 'v777'"
        ).fetchone()[0]
        assert matches == 1
    finally:
        con.close()


def test_error_while_iterating_provenance_raises_and_keeps_tables(tmp_path):
    db_path = tmp_path / "build.duckdb"
    _make_table(db_path, rows=[(9, "keep")])

    def provenance():
        yield record_loader.ProvenanceRow(
            entity="t",
            entity_key="1",
            field="v",
            source_id="s.csv",
            location="row 1, column v",
            quote="a",
            confidence=1.0,
        )
        raise RuntimeError("stop")

    batch = record_loader.RowBatch(
        entity="t",
        columns=["id", "v"],
        types=["integer", "string(16)"],
        rows=[["1", "a"]],
        provenance=provenance(),
    )

    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.load("duckdb", str(db_path), "", "main", [batch])
    assert "stop" in str(excinfo.value)

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute("SELECT id, v FROM main.t").fetchall()
    finally:
        con.close()
    assert rows == [(9, "keep")]