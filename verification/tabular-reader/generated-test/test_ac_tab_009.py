# hotdocs-criterion: sha256:b9004c5491117d1ad28549ac04fe552159f065dffe8ae0340504af344705c96b
import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TEXT = "item,price\nCafé,3\n"


def test_utf16_le_with_mark(tmp_path):
    path = tmp_path / "u.csv"
    path.write_bytes(b"\xff\xfe" + TEXT.encode("utf-16-le"))

    table = tabular_reader.read_table(str(path), repo_root=str(tmp_path))

    assert field(table, "columns") == ["item", "price"]
    assert field(table, "rows") == [["Café", "3"]]


def test_utf16_be_without_mark(tmp_path):
    path = tmp_path / "n.csv"
    path.write_bytes(TEXT.encode("utf-16-be"))

    table = tabular_reader.read_table(str(path), repo_root=str(tmp_path))

    assert field(table, "rows") == [["Café", "3"]]


def test_damaged_utf8_keeps_bad_byte_as_lone_surrogate(tmp_path):
    path = tmp_path / "d.csv"
    path.write_bytes(b"item,price\nCaf\xc3\xa9,3\nCr\xc3\xa8me,\xff\n")

    table = tabular_reader.read_table(str(path), repo_root=str(tmp_path))

    assert field(table, "rows") == [["Café", "3"], ["Crème", "\udcff"]]