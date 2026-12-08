# hotdocs-criterion: sha256:8deef3e5513d3a6f11e0c8640de03f9daaf8aa145c9111abde552144d34317c7
"""AC-TAB-001: read_table on a BOM-prefixed, semicolon-delimited CSV file."""

import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_read_table_csv_bom_semicolon_blank_lines_quotes(tmp_path):
    path = tmp_path / "people.csv"
    content = "id;name;city\n1; Ada ;Paris\n\n;;\n2;\"Bo;b\";\n"
    path.write_bytes(b"\xef\xbb\xbf" + content.encode("utf-8"))

    table = tabular_reader.read_table(str(path))

    assert field(table, "name") == "people"
    assert list(field(table, "columns")) == ["id", "name", "city"]
    rows = [list(row) for row in field(table, "rows")]
    assert rows == [["1", "Ada", "Paris"], ["2", "Bo;b", None]]