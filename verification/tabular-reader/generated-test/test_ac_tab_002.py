# hotdocs-criterion: sha256:86debbdab7045374293cf08169d5f9dacd2e725520bea58ba667a75fd5235acb
import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_cp1252_fallback_decodes_non_utf8_bytes(tmp_path):
    path = tmp_path / "prices.csv"
    path.write_bytes(b"item,price\nCaf\xe9,3\n")

    table = tabular_reader.read_table(str(path))

    assert field(table, "rows") == [["Caf\u00e9", "3"]]


def test_tsv_uses_tab_delimiter(tmp_path):
    path = tmp_path / "t.tsv"
    path.write_bytes(b"a\tb\n1\t2\n")

    table = tabular_reader.read_table(str(path))

    assert field(table, "columns") == ["a", "b"]
    assert field(table, "rows") == [["1", "2"]]


def test_single_column_csv_without_any_delimiter(tmp_path):
    path = tmp_path / "one.csv"
    path.write_bytes(b"only\nx\n")

    table = tabular_reader.read_table(str(path))

    assert field(table, "columns") == ["only"]
    assert field(table, "rows") == [["x"]]