# hotdocs-criterion: sha256:99b8e6c824cce6511b1f0b29a429f1abd458e8007b796449c75a2fa267d05741
import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_tab_006_messy_header_and_ragged_rows(tmp_path):
    path = tmp_path / "messy.csv"
    path.write_bytes("id,,id,name\n1,x,2\n3,y,4,Zed,extra\n".encode("utf-8"))

    table = tabular_reader.read_table(str(path))

    columns = field(table, "columns")
    rows = field(table, "rows")

    assert list(columns) == ["id", "column_2", "id_2", "name", "column_5"]
    assert [list(row) for row in rows] == [
        ["1", "x", "2", None, None],
        ["3", "y", "4", "Zed", "extra"],
    ]
    for row in rows:
        assert len(row) == len(columns)