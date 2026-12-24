# hotdocs-criterion: sha256:9564d9fc9457fd7d4a2528f88d4329cc2a6e84774fc847c928f17414ad322bb3
"""AC-TAB-002 (covers R-TAB-001): delimited text decoding, delimiter and header."""

import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _read(path, tmp_path):
    # A fresh repo_root without a gen/ directory makes the component fall
    # back to the tool's own copy of text-decoder.
    root = tmp_path / "repo"
    root.mkdir(exist_ok=True)
    return tabular_reader.read_table(str(path), repo_root=str(root))


def test_cp1252_csv_decodes_cells(tmp_path):
    path = tmp_path / "prices.csv"
    path.write_bytes(b"item,price\nCaf\xe9,3\n")

    table = _read(path, tmp_path)

    assert field(table, "rows") == [["Caf\u00e9", "3"]]
    assert field(table, "columns") == ["item", "price"]


def test_tsv_uses_tab_delimiter(tmp_path):
    path = tmp_path / "t.tsv"
    path.write_bytes(b"a\tb\n1\t2\n")

    table = _read(path, tmp_path)

    assert field(table, "columns") == ["a", "b"]
    assert field(table, "rows") == [["1", "2"]]


def test_single_column_csv(tmp_path):
    path = tmp_path / "one.csv"
    path.write_bytes(b"only\nx\n")

    table = _read(path, tmp_path)

    assert field(table, "columns") == ["only"]
    assert field(table, "rows") == [["x"]]