# hotdocs-criterion: sha256:3bfcc862101e2c24bb2bd3ea6c65bd92d6d9f0b9b960c792ffc33e643d21dd33
import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_tab_001_csv_bom_semicolon_blank_lines_and_quoting(tmp_path):
    content = "id;name;city\n1; Ada ;Paris\n\n;;\n2;\"Bo;b\";\n"
    data = b"\xef\xbb\xbf" + content.encode("utf-8")
    path = tmp_path / "people.csv"
    path.write_bytes(data)

    result = tabular_reader.read_table(str(path))

    assert field(result, "name") == "people"
    assert field(result, "columns") == ["id", "name", "city"]
    assert field(result, "rows") == [
        ["1", "Ada", "Paris"],
        ["2", "Bo;b", None],
    ]

    expected = tabular_reader.Table(
        name="people",
        columns=["id", "name", "city"],
        rows=[["1", "Ada", "Paris"], ["2", "Bo;b", None]],
    )
    assert result == expected