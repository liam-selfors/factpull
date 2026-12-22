# hotdocs-criterion: sha256:c600a9c6cc92b9d3493813706c72fa49f9cf43bc796d80fbe7e0a9e92fb7859d
"""AC-LOAD-010: duckdb load keeps None, a literal backslash-N, the empty string and plain text distinct."""

from collections import Counter

import pytest

import record_loader

duckdb = pytest.importorskip("duckdb")


def test_ac_load_010_duckdb_null_backslash_n_and_empty_string_load_exactly(tmp_path):
    db_path = str(tmp_path / "build.duckdb")

    con = duckdb.connect(db_path)
    try:
        con.execute('CREATE TABLE main.tags ("value" VARCHAR)')
    finally:
        con.close()

    batch = record_loader.RowBatch(
        entity="tags",
        columns=["value"],
        types=["string"],
        rows=[[None], ["\\N"], [""], ["x"]],
        provenance=[],
    )

    result = record_loader.load("duckdb", db_path, "", "main", [batch])

    assert dict(result) == {"tags": 4, "factpull_provenance": 0}

    con = duckdb.connect(db_path)
    try:
        rows = con.execute('SELECT "value" FROM main.tags').fetchall()
    finally:
        con.close()

    values = [row[0] for row in rows]
    assert len(values) == 4
    assert Counter(values) == Counter([None, "\\N", "", "x"])
    # Spell out the distinction the criterion cares about.
    assert values.count(None) == 1
    assert values.count("\\N") == 1
    assert values.count("") == 1
    assert values.count("x") == 1
    assert "\\N" == chr(92) + "N"