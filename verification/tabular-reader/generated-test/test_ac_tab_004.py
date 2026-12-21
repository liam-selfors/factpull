# hotdocs-criterion: sha256:a0a79f00fd819bdae34c2b71e5de04680e8aaa0de591e47f34e03e08dd24370c
import openpyxl
import pytest

import tabular_reader


def _build_workbook(path):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name in ["Summary", "Orders"]:
        ws = wb.create_sheet(title=name)
        ws.append(["id", "name"])
    wb.save(str(path))


def test_ac_tab_004_missing_sheet_raises_with_sheet_name(tmp_path):
    path = tmp_path / "book.xlsx"
    _build_workbook(path)

    with pytest.raises(tabular_reader.TableReadError) as excinfo:
        tabular_reader.read_table(str(path), sheet="Missing")

    assert "Missing" in str(excinfo.value)