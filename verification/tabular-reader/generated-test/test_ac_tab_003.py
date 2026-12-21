# hotdocs-criterion: sha256:9fdc0467c397099278b408da84cbb30c881280d7b064088769827019a19c44e6
from datetime import date, datetime

import openpyxl

import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_workbook(tmp_path):
    path = tmp_path / "book.xlsx"
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    wb.create_sheet("Summary")
    orders = wb.create_sheet("Orders")
    orders.append([None, None, None, None, None])
    orders.append(["id", "when", "total", "paid", "day"])
    orders.append([1, datetime(2025, 3, 1, 0, 0), 12.5, True, date(2025, 3, 2)])
    orders.append([2.0, datetime(2025, 3, 1, 9, 30, 0), 7, False, None])
    wb.save(str(path))
    return path


def test_ac_tab_003_reads_named_excel_sheet_and_lists_sheets(tmp_path):
    path = _build_workbook(tmp_path)

    table = tabular_reader.read_table(str(path), sheet="Orders")

    assert field(table, "name") == "book.Orders"
    assert list(field(table, "columns")) == ["id", "when", "total", "paid", "day"]
    rows = [list(r) for r in field(table, "rows")]
    assert rows == [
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

    assert list(tabular_reader.list_sheets(str(path))) == ["Summary", "Orders"]