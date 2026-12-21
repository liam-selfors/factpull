# hotdocs-criterion: sha256:baaa49245706e166e0ec6800e028b004e7a731e07d846cdceacd129e59a98bf5
import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_cp1252_fallback_decoding(tmp_path):
    path = tmp_path / "prices.csv"
    data = b"item,price\nCaf\xe9,3\n"
    # Precondition: the bytes are not valid UTF-8.
    try:
        data.decode("utf-8")
        valid_utf8 = True
    except UnicodeDecodeError:
        valid_utf8 = False
    assert not valid_utf8
    path.write_bytes(data)

    table = tabular_reader.read_table(str(path))

    assert field(table, "rows") == [["Caf\u00e9", "3"]]


def test_tsv_uses_tab_delimiter(tmp_path):
    path = tmp_path / "t.tsv"
    path.write_bytes(b"a\tb\n1\t2\n")

    table = tabular_reader.read_table(str(path))

    assert field(table, "columns") == ["a", "b"]
    assert field(table, "rows") == [["1", "2"]]


def test_single_column_csv(tmp_path):
    path = tmp_path / "one.csv"
    path.write_bytes(b"only\nx\n")

    table = tabular_reader.read_table(str(path))

    assert field(table, "columns") == ["only"]
    assert field(table, "rows") == [["x"]]