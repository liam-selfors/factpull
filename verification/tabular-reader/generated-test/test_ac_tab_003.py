# hotdocs-criterion: sha256:b0ec262226c254143f1f15b55c5f03f4d189cb6d4cffb4adf6adcdf44360209d
from datetime import date, datetime

import openpyxl

import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_workbook(path):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    wb.create_sheet("Summary")
    orders = wb.create_sheet("Orders")
    orders.append([None, None, None, None, None])
    orders.append(["id", "when", "total", "paid", "day"])
    orders.append([1, datetime(2025, 3, 1, 0, 0), 12.5, True, date(2025, 3, 2)])
    orders.append([2.0, datetime(2025, 3, 1, 9, 30, 0), 7, False, None])
    wb.save(str(path))


def test_ac_tab_003_reads_named_excel_sheet(tmp_path):
    path = tmp_path / "book.xlsx"
    _make_workbook(path)

    table = tabular_reader.read_table(str(path), sheet="Orders")

    assert field(table, "name") == "book.Orders"
    assert field(table, "columns") == ["id", "when", "total", "paid", "day"]
    assert field(table, "rows") == [
        ["1", "2025-03-01", "12.5", "true", "2025-03-02"],
        ["2", "2025-03-01T09:30:00", "7", "false", None],
    ]

    expected = tabular_reader.Table(
        name="book.Orders",
        columns=["id", "when", "total", "paid", "day"],
        rows=[
            ["1", "2025-03-01", "12.5", "true", "2025-03-02"],
            ["2", "2025-03-01T09:30:00", "7", "false", None],
        ],
    )
    assert table == expected


def test_ac_tab_003_list_sheets_in_workbook_order(tmp_path):
    path = tmp_path / "book.xlsx"
    _make_workbook(path)

    assert tabular_reader.list_sheets(str(path)) == ["Summary", "Orders"]