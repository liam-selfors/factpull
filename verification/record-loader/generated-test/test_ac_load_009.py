# hotdocs-criterion: sha256:7df511d91dcf18dd5390507710ad9863712221459e9b69af2ace02e37e74713f
import os

import duckdb
import pytest

import record_loader


N = 50000


def _make_table(path, rows=()):
    con = duckdb.connect(path)
    try:
        con.execute('CREATE TABLE main.t (id INTEGER, v VARCHAR)')
        for r in rows:
            con.execute('INSERT INTO main.t VALUES (?, ?)', list(r))
    finally:
        con.close()


def test_ac_load_009_generator_provenance_streamed_once(tmp_path):
    path = str(tmp_path / "db.duckdb")
    _make_table(path)

    starts = {"count": 0}

    def provenance():
        starts["count"] += 1
        for i in range(1, N + 1):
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
        rows=[[str(i), "v" + str(i)] for i in range(1, N + 1)],
        provenance=provenance(),
    )

    result = record_loader.load("duckdb", path, "", "main", [batch])

    assert dict(result) == {"t": N, "factpull_provenance": N}
    assert starts["count"] == 1

    con = duckdb.connect(path)
    try:
        total = con.execute(
            'SELECT count(*) FROM main."factpull_provenance"'
        ).fetchone()[0]
        assert total == N
        matches = con.execute(
            'SELECT count(*) FROM main."factpull_provenance" '
            "WHERE entity_key = '777' AND quote = 'v777'"
        ).fetchone()[0]
        assert matches == 1
        assert con.execute('SELECT count(*) FROM main.t').fetchone()[0] == N
    finally:
        con.close()


def test_ac_load_009_provenance_error_rolls_back(tmp_path):
    path = str(tmp_path / "db.duckdb")
    _make_table(path, rows=[(9, "keep")])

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
        record_loader.load("duckdb", path, "", "main", [batch])
    assert "stop" in str(excinfo.value)

    con = duckdb.connect(path)
    try:
        rows = con.execute('SELECT id, v FROM main.t ORDER BY id').fetchall()
    finally:
        con.close()
    assert [tuple(r) for r in rows] == [(9, "keep")]