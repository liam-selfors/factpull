# hotdocs-criterion: sha256:8165d2ac952929f4fecc96ab54b300c903db45d4f9eb4b2e14efeb9461bfb924
import csv

import pytest

import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_reads_very_large_quoted_cell(tmp_path):
    big_body = "a,\r\n" * 100000
    content = "id,body\n1,\"" + big_body + "\"\n2,x\n"
    path = tmp_path / "big.csv"
    path.write_bytes(content.encode("utf-8"))

    table = tabular_reader.read_table(str(path))

    assert isinstance(table, tabular_reader.Table)
    assert field(table, "columns") == ["id", "body"]
    rows = field(table, "rows")
    assert len(rows) == 2
    assert rows[0][0] == "1"
    assert rows[0][1] == big_body.strip()
    assert rows[1] == ["2", "x"]


def test_csv_error_becomes_table_read_error_naming_file(tmp_path, monkeypatch):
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