# hotdocs-criterion: sha256:37d02fea4b077f058da9517a119a373bf2078ab3d59eebd57215424d1fed3398
import pytest

import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    with open(path, "wb") as handle:
        handle.write(text.encode("utf-8"))
    return str(path)


def test_unsupported_extension_raises(tmp_path):
    path = _write(tmp_path / "notes.json", "{}")
    with pytest.raises(tabular_reader.TableReadError) as excinfo:
        tabular_reader.read_table(path)
    assert "unsupported" in str(excinfo.value)


def test_blank_csv_raises_empty(tmp_path):
    path = _write(tmp_path / "blank.csv", "\n  \n")
    with pytest.raises(tabular_reader.TableReadError) as excinfo:
        tabular_reader.read_table(path)
    assert "empty" in str(excinfo.value)


def test_header_only_csv_returns_table_with_no_rows(tmp_path):
    path = _write(tmp_path / "head.csv", "a,b\n")
    table = tabular_reader.read_table(path)
    assert field(table, "name") == "head"
    assert list(field(table, "columns")) == ["a", "b"]
    assert list(field(table, "rows")) == []