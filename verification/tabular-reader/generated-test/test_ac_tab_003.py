# hotdocs-criterion: sha256:dab6e17b96ab4e998ecedf424ffd2a4795821658088fb47954d798776c2e9d6f
"""AC-TAB-003: read_table on an .xlsx workbook reads the named sheet, renders
cells per the interface's Excel rules, names the table <stem>.<sheet>, and
list_sheets returns worksheet names in workbook order."""

from datetime import date, datetime

import openpyxl

import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_workbook(path):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    wb.create_sheet("Summary")
    orders = wb.create_sheet("Orders")
    orders.append([None, None, None, None, None])
    orders.append(["id", "when", "total", "paid", "day"])
    orders.append([1, datetime(2025, 3, 1, 0, 0), 12.5, True, date(2025, 3, 2)])
    orders.append([2.0, datetime(2025, 3, 1, 9, 30, 0), 7, False, None])
    wb.save(str(path))


def test_ac_tab_003_read_orders_sheet_and_list_sheets(tmp_path):
    path = tmp_path / "book.xlsx"
    _build_workbook(path)

    table = tabular_reader.read_table(str(path), sheet="Orders")

    expected_columns = ["id", "when", "total", "paid", "day"]
    expected_rows = [
        ["1", "2025-03-01", "12.5", "true", "2025-03-02"],
        ["2", "2025-03-01T09:30:00", "7", "false", None],
    ]

    assert field(table, "name") == "book.Orders"
    assert list(field(table, "columns")) == expected_columns
    assert [list(r) for r in field(table, "rows")] == expected_rows

    expected = tabular_reader.Table(
        name="book.Orders",
        columns=expected_columns,
        rows=expected_rows,
    )
    assert table == expected

    assert list(tabular_reader.list_sheets(str(path))) == ["Summary", "Orders"]