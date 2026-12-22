# hotdocs-criterion: sha256:3908084d4c89a256e850674ace89569fe177f1dd1c889cdae2787b52351529dd
"""AC-LOAD-010 (covers R-LOAD-004): a DuckDB load through the CSV file and
COPY keeps None, the text \\N, the empty string and an ordinary value apart."""

from collections import Counter

import duckdb

import record_loader


def test_ac_load_010_null_backslash_n_and_empty_string_load_exactly(tmp_path):
    db_path = str(tmp_path / "target.duckdb")

    con = duckdb.connect(db_path)
    try:
        con.execute('CREATE TABLE main.tags ("value" VARCHAR)')
    finally:
        con.close()

    backslash_n = "\\N"
    assert len(backslash_n) == 2 and backslash_n[0] == "\\" and backslash_n[1] == "N"

    batch = record_loader.RowBatch(
        entity="tags",
        columns=["value"],
        types=["string"],
        rows=[[None], [backslash_n], [""], ["x"]],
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
    assert Counter(values) == Counter([None, backslash_n, "", "x"])
    assert values.count(None) == 1
    assert values.count(backslash_n) == 1
    assert values.count("") == 1
    assert values.count("x") == 1