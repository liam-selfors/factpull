# hotdocs-criterion: sha256:bd64d65c48985c68f18fcfa983464458a522439e8490ab41b4592f674336517a
import os
import tempfile

import duckdb
import pytest

import record_loader


def _make_table(path, rows=()):
    con = duckdb.connect(path)
    try:
        con.execute("CREATE TABLE IF NOT EXISTS main.notes (note_id INTEGER, body VARCHAR)")
        for row in rows:
            con.execute("INSERT INTO main.notes VALUES (?, ?)", list(row))
    finally:
        con.close()


def _read_notes(path):
    con = duckdb.connect(path)
    try:
        return con.execute(
            "SELECT note_id, body FROM main.notes ORDER BY note_id"
        ).fetchall()
    finally:
        con.close()


@pytest.fixture
def isolated_tmp(tmp_path, monkeypatch):
    scratch = tmp_path / "scratch_tmp"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    return scratch


def test_ac_load_008_line_breaks_and_large_cells_load_exactly(tmp_path, isolated_tmp):
    path = str(tmp_path / "db.duckdb")
    _make_table(path)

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

    rows = _read_notes(path)
    assert len(rows) == 3
    assert rows[0] == (1, "a\r\nb")
    assert rows[1] == (2, "c\rd")
    assert rows[2][0] == 3
    assert rows[2][1] == big

    # No temporary file or directory left behind.
    assert os.listdir(str(isolated_tmp)) == []


def test_ac_load_008_unencodable_cell_raises_and_keeps_previous_rows(tmp_path, isolated_tmp):
    path = str(tmp_path / "db.duckdb")
    _make_table(path, rows=[(9, "keep")])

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

    # No temporary file or directory left behind.
    assert os.listdir(str(isolated_tmp)) == []