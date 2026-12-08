# hotdocs-criterion: sha256:7a75ffd0da4658efd1ccca82eb5553c9999aa82ec6e5b8105259dc25627cc3e2
"""AC-TAB-006: empty header cells, repeated header names, short rows and long
rows are normalised so every row has len(columns) cells (R-TAB-004)."""

import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_tab_006_messy_header_and_ragged_rows(tmp_path):
    path = tmp_path / "messy.csv"
    path.write_bytes(b"id,,id,name\n1,x,2\n3,y,4,Zed,extra\n")

    table = tabular_reader.read_table(str(path))

    columns = list(field(table, "columns"))
    rows = [list(row) for row in field(table, "rows")]

    assert columns == ["id", "column_2", "id_2", "name", "column_5"]
    assert rows == [
        ["1", "x", "2", None, None],
        ["3", "y", "4", "Zed", "extra"],
    ]
    for row in rows:
        assert len(row) == len(columns)