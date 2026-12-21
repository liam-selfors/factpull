# hotdocs-criterion: sha256:a2d96be0d9cf22be63fec514260aab09270c8176f63e40ef877db386a8479833
import duckdb
import pytest

import record_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_db(path, rows=()):
    con = duckdb.connect(path)
    try:
        con.execute("CREATE TABLE main.t (id INTEGER, v VARCHAR)")
        for r in rows:
            con.execute("INSERT INTO main.t VALUES (?, ?)", list(r))
    finally:
        con.close()


def test_ac_load_009_streams_generator_provenance_once(tmp_path):
    path = str(tmp_path / "db.duckdb")
    _make_db(path)

    n = 50000
    starts = {"count": 0}

    def prov():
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
        provenance=prov(),
    )

    result = record_loader.load("duckdb", path, "", "main", [batch])

    assert dict(result) == {"t": n, "factpull_provenance": n}
    assert starts["count"] == 1

    con = duckdb.connect(path)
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


def test_ac_load_009_provenance_error_rolls_back(tmp_path):
    path = str(tmp_path / "db.duckdb")
    _make_db(path, rows=[(9, "keep")])

    def prov():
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
        provenance=prov(),
    )

    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.load("duckdb", path, "", "main", [batch])
    assert "stop" in str(excinfo.value)

    con = duckdb.connect(path)
    try:
        rows = con.execute("SELECT id, v FROM main.t ORDER BY id").fetchall()
    finally:
        con.close()
    assert rows == [(9, "keep")]