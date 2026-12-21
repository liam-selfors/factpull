# hotdocs-criterion: sha256:ca49c7e4ce6c8f5b9648a46521ba7264a0d881c98ca97dbf088dd62286ac76d9
import duckdb
import pytest

import record_loader


def _make_table(path, rows=()):
    con = duckdb.connect(path)
    try:
        con.execute('CREATE TABLE main.t (id INTEGER, v VARCHAR)')
        for r in rows:
            con.execute('INSERT INTO main.t VALUES (?, ?)', list(r))
    finally:
        con.close()


def test_ac_load_009_streams_one_pass_provenance(tmp_path):
    path = str(tmp_path / "db.duckdb")
    _make_table(path)

    n = 50000
    started = {"count": 0}

    def gen():
        started["count"] += 1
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
        provenance=gen(),
    )

    result = record_loader.load("duckdb", path, "", "main", [batch])

    assert dict(result) == {"t": n, "factpull_provenance": n}
    assert started["count"] == 1

    con = duckdb.connect(path)
    try:
        total = con.execute('SELECT count(*) FROM main."factpull_provenance"').fetchone()[0]
        assert total == n
        matches = con.execute(
            'SELECT count(*) FROM main."factpull_provenance" '
            "WHERE entity_key = '777' AND quote = 'v777'"
        ).fetchone()[0]
        assert matches == 1
        assert con.execute('SELECT count(*) FROM main.t').fetchone()[0] == n
    finally:
        con.close()


def test_ac_load_009_failing_provenance_rolls_back(tmp_path):
    path = str(tmp_path / "db.duckdb")
    _make_table(path, rows=[(9, "keep")])

    def gen():
        yield record_loader.ProvenanceRow(
            entity="t",
            entity_key="1",
            field="v",
            source_id="s.csv",
            location="row 1, column v",
            quote="v1",
            confidence=1.0,
        )
        raise RuntimeError("stop")

    batch = record_loader.RowBatch(
        entity="t",
        columns=["id", "v"],
        types=["integer", "string(16)"],
        rows=[["1", "v1"], ["2", "v2"]],
        provenance=gen(),
    )

    with pytest.raises(Exception):
        record_loader.load("duckdb", path, "", "main", [batch])

    con = duckdb.connect(path)
    try:
        rows = con.execute('SELECT id, v FROM main.t ORDER BY id').fetchall()
    finally:
        con.close()
    assert rows == [(9, "keep")]