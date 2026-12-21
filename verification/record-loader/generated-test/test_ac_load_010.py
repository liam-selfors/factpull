# hotdocs-criterion: sha256:1be7f4af4713c981125ba97cc2fb0d7048d5069a43d674e0f2d9722672f78676
import duckdb

import record_loader


def test_ac_load_010_duckdb_null_backslash_n_empty_and_text_load_exactly(tmp_path):
    db_path = str(tmp_path / "test.duckdb")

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

    assert result == {"tags": 4, "factpull_provenance": 0}

    con = duckdb.connect(db_path)
    try:
        rows = con.execute('SELECT "value" FROM main.tags').fetchall()
    finally:
        con.close()

    values = [r[0] for r in rows]
    assert len(values) == 4

    def sort_key(v):
        return (0, "") if v is None else (1, v)

    expected = [None, "\\N", "", "x"]
    assert sorted(values, key=sort_key) == sorted(expected, key=sort_key)

    # Make the distinctions explicit: exactly one NULL, and the text cells
    # are the literal two characters backslash + N, the empty string, and x.
    assert values.count(None) == 1
    assert values.count("\\N") == 1
    assert "\\N" == chr(92) + "N"
    assert values.count("") == 1
    assert values.count("x") == 1