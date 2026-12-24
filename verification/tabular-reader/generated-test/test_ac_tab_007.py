# hotdocs-criterion: sha256:af8b4fbff0e769d5ff5349e2df44098e7607eb6391c5e0eac1fb6e44a2313641
import csv

import pytest

import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture(autouse=True)
def _restore_field_size_limit():
    original = csv.field_size_limit()
    yield
    csv.field_size_limit(original)


def test_huge_quoted_cell_is_read_whole(tmp_path):
    body = "a,\r\n" * 100000
    content = "id,body\n1,\"" + body + "\"\n2,x\n"
    path = tmp_path / "big.csv"
    path.write_bytes(content.encode("utf-8"))

    table = tabular_reader.read_table(str(path))

    assert field(table, "columns") == ["id", "body"]
    rows = field(table, "rows")
    assert len(rows) == 2
    assert rows[0][0] == "1"
    assert rows[0][1] == body.strip()
    assert rows[1] == ["2", "x"]


def test_csv_error_becomes_table_read_error_naming_file(tmp_path, monkeypatch):
    path = tmp_path / "bad.csv"
    path.write_bytes(b"a,b\n1,2\n")

    def fake_reader(*args, **kwargs):
        raise csv.Error("boom")

    monkeypatch.setattr(csv, "reader", fake_reader)

    with pytest.raises(tabular_reader.TableReadError) as excinfo:
        tabular_reader.read_table(str(path))

    assert not isinstance(excinfo.value, csv.Error)
    message = str(excinfo.value)
    assert "bad.csv" in message
    assert "boom" in message