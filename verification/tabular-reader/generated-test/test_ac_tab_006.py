# hotdocs-criterion: sha256:95b5ccf1f99eaeaee25c044c4c4394404f0b21fb145801fb50e5260ccd45faad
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