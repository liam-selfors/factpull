# hotdocs-criterion: sha256:e571539d50ad380718f9ed9b1dabce3cd34eea450ecd7cd236778ec52a0a5e78
import pytest

import record_loader

duckdb = pytest.importorskip("duckdb")


def _make_db(path, rows=()):
    con = duckdb.connect(str(path))
    try:
        con.execute("CREATE TABLE main.notes (note_id INTEGER, body VARCHAR)")
        for note_id, body in rows:
            con.execute("INSERT INTO main.notes VALUES (?, ?)", [note_id, body])
    finally:
        con.close()


def _read_notes(path):
    con = duckdb.connect(str(path))
    try:
        return con.execute(
            "SELECT note_id, body FROM main.notes ORDER BY note_id"
        ).fetchall()
    finally:
        con.close()


def test_ac_load_008_line_breaks_and_large_cell_round_trip(tmp_path):
    db_path = tmp_path / "target.duckdb"
    _make_db(db_path)

    big = "x" * 3000000
    batch = record_loader.RowBatch(
        entity="notes",
        columns=["note_id", "body"],
        types=["integer", "string"],
        rows=[["1", "a\r\nb"], ["2", "c\rd"], ["3", big]],
        provenance=[],
    )

    result = record_loader.load("duckdb", str(db_path), "", "main", [batch])

    assert dict(result) == {"notes": 3, "factpull_provenance": 0}

    rows = _read_notes(db_path)
    assert len(rows) == 3
    assert rows[0] == (1, "a\r\nb")
    assert rows[1] == (2, "c\rd")
    assert rows[2][0] == 3
    assert len(rows[2][1]) == 3000000
    assert rows[2][1] == big


def test_ac_load_008_unencodable_cell_raises_and_rolls_back(tmp_path):
    db_path = tmp_path / "target.duckdb"
    _make_db(db_path, rows=[(9, "keep")])

    batch = record_loader.RowBatch(
        entity="notes",
        columns=["note_id", "body"],
        types=["integer", "string"],
        rows=[["1", "ok"], ["2", "bad \ud800 text"]],
        provenance=[],
    )

    with pytest.raises(record_loader.LoadError):
        record_loader.load("duckdb", str(db_path), "", "main", [batch])

    assert _read_notes(db_path) == [(9, "keep")]