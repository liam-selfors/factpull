# hotdocs-criterion: sha256:fdd565baac0aa9bf17a90be11fef76ade33498b6c1e47b96804f70b5ce98a9a0
import openpyxl
import pytest

import tabular_reader


def _make_workbook(path):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name in ("Summary", "Orders"):
        ws = wb.create_sheet(title=name)
        ws.append(["id", "name"])
    wb.save(str(path))


def test_ac_tab_004_missing_sheet_raises_with_sheet_name(tmp_path):
    path = tmp_path / "book.xlsx"
    _make_workbook(path)

    with pytest.raises(tabular_reader.TableReadError) as excinfo:
        tabular_reader.read_table(str(path), sheet="Missing")

    assert "Missing" in str(excinfo.value)