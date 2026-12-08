# hotdocs-criterion: sha256:82e63c2ed3efa99e5682e0d3e0f4939f6db9a02828055cc0928907e969a73989
"""AC-TAB-003: read_table on an .xlsx file reads the named sheet, renders
cells per the Excel rules, names the table <stem>.<sheet>, and list_sheets
returns worksheet names in workbook order."""

from datetime import date, datetime

import openpyxl

import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_workbook(path):
    wb = openpyxl.Workbook()
    summary = wb.active
    summary.title = "Summary"
    orders = wb.create_sheet("Orders")

    # Row 1 is left entirely empty (an all-empty row).
    rows = [
        ["id", "when", "total", "paid", "day"],
        [1, datetime(2025, 3, 1, 0, 0), 12.5, True, date(2025, 3, 2)],
        [2.0, datetime(2025, 3, 1, 9, 30, 0), 7, False, None],
    ]
    for r_offset, row in enumerate(rows):
        for c_idx, value in enumerate(row, start=1):
            if value is not None:
                orders.cell(row=2 + r_offset, column=c_idx, value=value)

    wb.save(str(path))


def test_ac_tab_003_read_excel_sheet_and_list_sheets(tmp_path):
    path = tmp_path / "book.xlsx"
    _make_workbook(path)

    table = tabular_reader.read_table(str(path), sheet="Orders")

    expected_columns = ["id", "when", "total", "paid", "day"]
    expected_rows = [
        ["1", "2025-03-01", "12.5", "true", "2025-03-02"],
        ["2", "2025-03-01T09:30:00", "7", "false", None],
    ]

    assert field(table, "name") == "book.Orders"
    assert list(field(table, "columns")) == expected_columns
    assert [list(r) for r in field(table, "rows")] == expected_rows

    assert list(tabular_reader.list_sheets(str(path))) == ["Summary", "Orders"]