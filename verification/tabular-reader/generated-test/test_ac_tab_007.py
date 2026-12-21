# hotdocs-criterion: sha256:6df7e6e53882b16725fca48f6ffc729e3b78c110881ad64f999be5a341fb7ed5
import csv

import pytest

import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def restore_field_size_limit():
    original = csv.field_size_limit()
    yield
    csv.field_size_limit(original)


def test_reads_cell_larger_than_default_field_size_limit(tmp_path, restore_field_size_limit):
    big_cell = "a,\r\n" * 100000
    content = "id,body\n1,\"" + big_cell + "\"\n2,x\n"
    path = tmp_path / "big.csv"
    path.write_bytes(content.encode("utf-8"))

    table = tabular_reader.read_table(str(path))

    assert isinstance(table, tabular_reader.Table)
    assert list(field(table, "columns")) == ["id", "body"]
    rows = field(table, "rows")
    assert len(rows) == 2
    first = list(rows[0])
    assert first[0] == "1"
    assert first[1] == big_cell.strip()
    assert list(rows[1]) == ["2", "x"]


def test_csv_error_becomes_table_read_error_naming_file(tmp_path, monkeypatch, restore_field_size_limit):
    path = tmp_path / "bad.csv"
    path.write_bytes("a,b\n1,2\n".encode("utf-8"))

    def raising_reader(*args, **kwargs):
        raise csv.Error("boom")

    monkeypatch.setattr(csv, "reader", raising_reader)

    with pytest.raises(tabular_reader.TableReadError) as excinfo:
        tabular_reader.read_table(str(path))

    assert not isinstance(excinfo.value, csv.Error)
    message = str(excinfo.value)
    assert "bad.csv" in message
    assert "boom" in message