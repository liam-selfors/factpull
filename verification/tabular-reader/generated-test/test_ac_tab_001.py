# hotdocs-criterion: sha256:f8524690a301622e42d8874b1293feadf281363982e513410b383041503689d6
import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_tab_001_csv_with_bom_semicolon_blank_lines_and_quoted_cell(tmp_path):
    content = "id;name;city\n1; Ada ;Paris\n\n;;\n2;\"Bo;b\";\n"
    path = tmp_path / "people.csv"
    path.write_bytes(b"\xef\xbb\xbf" + content.encode("utf-8"))

    result = tabular_reader.read_table(str(path), repo_root=str(tmp_path))

    assert field(result, "name") == "people"
    assert field(result, "columns") == ["id", "name", "city"]
    assert field(result, "rows") == [["1", "Ada", "Paris"], ["2", "Bo;b", None]]

    expected = tabular_reader.Table(
        name="people",
        columns=["id", "name", "city"],
        rows=[["1", "Ada", "Paris"], ["2", "Bo;b", None]],
    )
    assert result == expected