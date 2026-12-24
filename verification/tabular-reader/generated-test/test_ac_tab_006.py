# hotdocs-criterion: sha256:685a05d2089f6cbb5bb2333730d0a99123ee578e7e7e367d29be249acc6c8271
import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_tab_006_messy_header_and_ragged_rows(tmp_path):
    path = tmp_path / "messy.csv"
    path.write_bytes("id,,id,name\n1,x,2\n3,y,4,Zed,extra\n".encode("utf-8"))

    table = tabular_reader.read_table(str(path), repo_root=str(tmp_path))

    columns = list(field(table, "columns"))
    rows = [list(row) for row in field(table, "rows")]

    assert columns == ["id", "column_2", "id_2", "name", "column_5"]
    assert rows == [
        ["1", "x", "2", None, None],
        ["3", "y", "4", "Zed", "extra"],
    ]
    for row in rows:
        assert len(row) == len(columns)