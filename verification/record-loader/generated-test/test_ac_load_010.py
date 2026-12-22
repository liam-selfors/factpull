# hotdocs-criterion: sha256:d3fcfeca90fcd0049c07291a4e590c8672184a4e41fd9771882c97da737dfec4
import collections
import os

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

    values = [r[0] for r in rows]
    assert len(values) == 4
    assert collections.Counter(values) == collections.Counter(
        [None, backslash_n, "", "x"]
    )
    # Distinguish NULL from the literal text \N and from the empty string.
    assert values.count(None) == 1
    assert values.count(backslash_n) == 1
    assert values.count("") == 1
    assert values.count("x") == 1
    assert os.path.exists(db_path)