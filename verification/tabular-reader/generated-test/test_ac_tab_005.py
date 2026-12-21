# hotdocs-criterion: sha256:152a10a4f91934e9a5722d4b444df2050d1b985d35cbbf7739ef11087a3cc07d
import pytest

import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_unsupported_extension_raises(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(tabular_reader.TableReadError) as excinfo:
        tabular_reader.read_table(str(path))
    assert "unsupported" in str(excinfo.value)


def test_blank_csv_raises_empty(tmp_path):
    path = tmp_path / "blank.csv"
    path.write_bytes(b"\n  \n")
    with pytest.raises(tabular_reader.TableReadError) as excinfo:
        tabular_reader.read_table(str(path))
    assert "empty" in str(excinfo.value)


def test_header_only_csv_returns_table_with_no_rows(tmp_path):
    path = tmp_path / "head.csv"
    path.write_bytes(b"a,b\n")
    table = tabular_reader.read_table(str(path))
    assert field(table, "name") == "head"
    assert field(table, "columns") == ["a", "b"]
    assert field(table, "rows") == []
    assert table == tabular_reader.Table(name="head", columns=["a", "b"], rows=[])