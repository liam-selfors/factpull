# hotdocs-criterion: sha256:07049690621b207f6a3f4af03ab806ba39c35beb9521038250cc2a5b6cd05c43
import pytest

import tabular_reader

openpyxl = pytest.importorskip("openpyxl")


def _make_workbook(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["metric", "value"])
    ws.append(["total", 3])
    ws2 = wb.create_sheet("Orders")
    ws2.append(["order_id", "amount"])
    ws2.append([1, 9.5])
    wb.save(str(path))


def test_missing_sheet_raises_table_read_error_naming_sheet(tmp_path):
    path = tmp_path / "book.xlsx"
    _make_workbook(path)

    with pytest.raises(tabular_reader.TableReadError) as excinfo:
        tabular_reader.read_table(str(path), sheet="Missing")

    assert "Missing" in str(excinfo.value)