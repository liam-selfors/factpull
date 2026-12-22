# hotdocs-criterion: sha256:e0aface55e9ac100e4f0557162657bfe84f99f7581f5aa0ae3c0b22e133afe63
import os

import duckdb
import pytest

import record_loader


def _make_db(tmp_path, rows=()):
    path = os.path.join(str(tmp_path), "build.duckdb")
    con = duckdb.connect(path)
    try:
        con.execute("CREATE TABLE main.notes (note_id INTEGER, body VARCHAR)")
        for row in rows:
            con.execute("INSERT INTO main.notes VALUES (?, ?)", list(row))
    finally:
        con.close()
    return path


def _read_notes(path):
    con = duckdb.connect(path)
    try:
        return con.execute(
            "SELECT note_id, body FROM main.notes ORDER BY note_id"
        ).fetchall()
    finally:
        con.close()


def test_line_breaks_and_large_cell_load_exactly(tmp_path):
    path = _make_db(tmp_path)
    big = "x" * 3000000
    batch = record_loader.RowBatch(
        entity="notes",
        columns=["note_id", "body"],
        types=["integer", "string"],
        rows=[["1", "a\r\nb"], ["2", "c\rd"], ["3", big]],
        provenance=[],
    )

    result = record_loader.load("duckdb", path, "", "main", [batch])

    assert dict(result) == {"notes": 3, "factpull_provenance": 0}

    got = _read_notes(path)
    assert len(got) == 3
    assert got[0] == (1, "a\r\nb")
    assert got[1] == (2, "c\rd")
    assert got[2][0] == 3
    assert len(got[2][1]) == 3000000
    assert got[2][1] == big


def test_unencodable_cell_raises_and_keeps_previous_rows(tmp_path):
    path = _make_db(tmp_path, rows=[(9, "keep")])
    batch = record_loader.RowBatch(
        entity="notes",
        columns=["note_id", "body"],
        types=["integer", "string"],
        rows=[["1", "ok"], ["2", "bad \ud800 text"]],
        provenance=[],
    )

    with pytest.raises(record_loader.LoadError):
        record_loader.load("duckdb", path, "", "main", [batch])

    assert _read_notes(path) == [(9, "keep")]