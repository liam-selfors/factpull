# hotdocs-criterion: sha256:5c89a0246669f236d68f08eaaf8c772ad8ebde3dc6bf315b03f18f42ec9bd972
import openpyxl
import pytest

import tabular_reader


def _build_workbook(path):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name in ("Summary", "Orders"):
        ws = wb.create_sheet(title=name)
        ws.append(["id", "name"])
    wb.save(str(path))


def test_ac_tab_004_missing_sheet_raises_with_sheet_name(tmp_path):
    path = tmp_path / "book.xlsx"
    _build_workbook(path)

    with pytest.raises(tabular_reader.TableReadError) as excinfo:
        tabular_reader.read_table(str(path), sheet="Missing")

    assert "Missing" in str(excinfo.value)