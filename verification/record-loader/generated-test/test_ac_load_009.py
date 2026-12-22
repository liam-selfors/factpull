# hotdocs-criterion: sha256:a400c7ed4021217ca798437ca51f6b3be17cda776e130df611fbfb408fdda284
import os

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


def test_ac_load_009_streams_provenance_generator_once(tmp_path):
    path = str(tmp_path / "db.duckdb")
    _make_table(path)

    n = 50000
    starts = {"count": 0}

    def gen():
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
        provenance=gen(),
    )

    result = record_loader.load("duckdb", path, "", "main", [batch])

    assert dict(result) == {"t": n, "factpull_provenance": n}
    assert starts["count"] == 1

    con = duckdb.connect(path)
    try:
        total = con.execute('SELECT count(*) FROM main."factpull_provenance"').fetchone()[0]
        assert total == n
        match = con.execute(
            'SELECT entity_key, quote FROM main."factpull_provenance" WHERE entity_key = ?',
            ["777"],
        ).fetchall()
        assert match == [("777", "v777")]
        t_count = con.execute('SELECT count(*) FROM main.t').fetchone()[0]
        assert t_count == n
    finally:
        con.close()


def test_ac_load_009_failing_provenance_generator_leaves_tables(tmp_path):
    path = str(tmp_path / "db.duckdb")
    _make_table(path, rows=[(9, "keep")])

    def gen():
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
        provenance=gen(),
    )

    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.load("duckdb", path, "", "main", [batch])
    assert "stop" in str(excinfo.value)

    con = duckdb.connect(path)
    try:
        rows = con.execute('SELECT id, v FROM main.t').fetchall()
    finally:
        con.close()
    assert rows == [(9, "keep")]