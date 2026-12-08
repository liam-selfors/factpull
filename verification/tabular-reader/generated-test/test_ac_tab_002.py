# hotdocs-criterion: sha256:7590b77b7c2784761495dc2f717b5328923f7ed7e52a7b168815de997e423b26
import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _as_lists(rows):
    return [list(r) for r in rows]


def test_cp1252_fallback_decoding(tmp_path):
    path = tmp_path / "prices.csv"
    data = "item,price\nCaf\xe9,3\n".encode("cp1252")
    # Precondition: not valid UTF-8
    try:
        data.decode("utf-8")
        valid_utf8 = True
    except UnicodeDecodeError:
        valid_utf8 = False
    assert not valid_utf8
    path.write_bytes(data)

    table = tabular_reader.read_table(str(path))

    assert _as_lists(field(table, "rows")) == [["Caf\u00e9", "3"]]


def test_tsv_uses_tab_delimiter(tmp_path):
    path = tmp_path / "t.tsv"
    path.write_bytes("a\tb\n1\t2\n".encode("utf-8"))

    table = tabular_reader.read_table(str(path))

    assert list(field(table, "columns")) == ["a", "b"]
    assert _as_lists(field(table, "rows")) == [["1", "2"]]


def test_single_column_csv(tmp_path):
    path = tmp_path / "one.csv"
    path.write_bytes("only\nx\n".encode("utf-8"))

    table = tabular_reader.read_table(str(path))

    assert list(field(table, "columns")) == ["only"]
    assert _as_lists(field(table, "rows")) == [["x"]]