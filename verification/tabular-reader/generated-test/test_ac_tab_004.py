# hotdocs-criterion: sha256:fc64e5a96160bdc252daf7bafbc0e94a549c47cfcffe6a1c355f074b878923aa
import openpyxl
import pytest

import tabular_reader


def build_workbook(path):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name in ["Summary", "Orders"]:
        ws = wb.create_sheet(title=name)
        ws.append(["id", "name"])
    wb.save(str(path))


def test_ac_tab_004_missing_sheet_raises_with_sheet_name(tmp_path):
    path = tmp_path / "book.xlsx"
    build_workbook(path)

    with pytest.raises(tabular_reader.TableReadError) as excinfo:
        tabular_reader.read_table(str(path), sheet="Missing")

    assert "Missing" in str(excinfo.value)