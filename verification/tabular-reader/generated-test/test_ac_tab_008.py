# hotdocs-criterion: sha256:c9b48b70fa55e4f31b7c4183436858c281db03c80192762433903d29db0afeca
import openpyxl

import tabular_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_csv_lines_count_skipped_blank_lines_and_multiline_cells(tmp_path):
    path = tmp_path / "gaps.csv"
    content = "\nid,note\n1,a\n\n,\n2,\"x\ny\"\n3,b\n"
    path.write_bytes(content.encode("utf-8"))

    table = tabular_reader.read_table(str(path))

    assert field(table, "rows") == [["1", "a"], ["2", "x\ny"], ["3", "b"]]
    assert list(field(table, "lines")) == [3, 6, 8]


def test_xlsx_lines_are_worksheet_row_numbers_counting_skipped_rows(tmp_path):
    path = tmp_path / "book.xlsx"
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    ws = wb.create_sheet("S")
    # Row 1: empty
    ws.cell(row=2, column=1, value="id")
    ws.cell(row=2, column=2, value="v")
    ws.cell(row=3, column=1, value="1")
    ws.cell(row=3, column=2, value="a")
    # Row 4: empty
    ws.cell(row=5, column=1, value="2")
    ws.cell(row=5, column=2, value="b")
    wb.save(str(path))

    table = tabular_reader.read_table(str(path), "S")

    assert field(table, "rows") == [["1", "a"], ["2", "b"]]
    assert list(field(table, "lines")) == [3, 5]