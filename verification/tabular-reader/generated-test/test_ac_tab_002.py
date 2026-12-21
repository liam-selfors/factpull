# hotdocs-criterion: sha256:497ccd10f261556e62cfbcb819a4b2ab9fd4e51f2812afc9bb0ad01d53c1550d
import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_cp1252_fallback_decodes_non_utf8_bytes(tmp_path):
    path = tmp_path / "prices.csv"
    data = "item,price\nCaf\xe9,3\n".encode("cp1252")
    # Precondition: the bytes are not valid UTF-8.
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    else:
        raise AssertionError("fixture bytes unexpectedly valid UTF-8")
    path.write_bytes(data)

    table = tabular_reader.read_table(str(path))

    assert field(table, "rows") == [["Café", "3"]]


def test_tsv_uses_tab_delimiter(tmp_path):
    path = tmp_path / "t.tsv"
    path.write_bytes("a\tb\n1\t2\n".encode("utf-8"))

    table = tabular_reader.read_table(str(path))

    assert field(table, "columns") == ["a", "b"]
    assert field(table, "rows") == [["1", "2"]]


def test_single_column_csv(tmp_path):
    path = tmp_path / "one.csv"
    path.write_bytes("only\nx\n".encode("utf-8"))

    table = tabular_reader.read_table(str(path))

    assert field(table, "columns") == ["only"]
    assert field(table, "rows") == [["x"]]