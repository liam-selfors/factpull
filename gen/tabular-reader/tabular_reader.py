"""Tabular Reader: reads CSV, TSV and Excel files into tables of text cells."""

import csv
import datetime
import io
import os
from dataclasses import dataclass

import openpyxl


class TableReadError(Exception):
    pass


@dataclass(eq=True)
class Table:
    name: str
    columns: list
    rows: list


_CSV_CANDIDATES = (",", ";", "\t", "|")


def _extension(path):
    return os.path.splitext(path)[1].lower()


def _stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def _decode(data):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252")


def _detect_delimiter(text):
    first_line = text.split("\n", 1)[0]
    counts = {c: 0 for c in _CSV_CANDIDATES}
    in_quotes = False
    for ch in first_line:
        if ch == '"':
            in_quotes = not in_quotes
        elif not in_quotes and ch in counts:
            counts[ch] += 1
    best = ","
    best_count = 0
    for c in _CSV_CANDIDATES:
        if counts[c] > best_count:
            best = c
            best_count = counts[c]
    return best


def _clean(cell):
    if cell is None:
        return None
    text = cell.strip()
    return text if text else None


def _build_table(name, raw_rows):
    rows = []
    for raw in raw_rows:
        cells = [_clean(c) for c in raw]
        if all(c is None for c in cells):
            continue
        rows.append(cells)
    if not rows:
        raise TableReadError(f"{name}: empty file, no header row")
    header = rows[0]
    data = rows[1:]

    columns = []
    seen = {}
    for i, cell in enumerate(header, start=1):
        base = cell if cell is not None else f"column_{i}"
        count = seen.get(base, 0) + 1
        seen[base] = count
        columns.append(base if count == 1 else f"{base}_{count}")

    width = max([len(columns)] + [len(r) for r in data])
    for n in range(len(columns) + 1, width + 1):
        columns.append(f"column_{n}")
    padded = [r + [None] * (width - len(r)) for r in data]
    return Table(name=name, columns=columns, rows=padded)


def _read_delimited(path, ext):
    with open(path, "rb") as fh:
        data = fh.read()
    text = _decode(data)
    delimiter = "\t" if ext == ".tsv" else _detect_delimiter(text)
    csv.field_size_limit(2**31 - 1)
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        raw_rows = list(reader)
    except csv.Error as exc:
        raise TableReadError(f"{path}: {exc}") from exc
    return _build_table(_stem(path), raw_rows)


def _render(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return repr(value)
    if isinstance(value, datetime.datetime):
        if value.time() == datetime.time(0, 0, 0):
            return value.strftime("%Y-%m-%d")
        return value.strftime("%Y-%m-%dT%H:%M:%S")
    if isinstance(value, datetime.date):
        return value.strftime("%Y-%m-%d")
    return str(value)


def _read_excel(path, sheet):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        names = wb.sheetnames
        if sheet is None:
            sheet_name = names[0]
        elif sheet in names:
            sheet_name = sheet
        else:
            raise TableReadError(f"{path}: no sheet named {sheet}")
        ws = wb[sheet_name]
        raw_rows = [[_render(v) for v in row] for row in ws.iter_rows(values_only=True)]
    finally:
        wb.close()
    return _build_table(f"{_stem(path)}.{sheet_name}", raw_rows)


def read_table(path, sheet=None):
    ext = _extension(path)
    if ext in (".csv", ".tsv"):
        return _read_delimited(path, ext)
    if ext == ".xlsx":
        return _read_excel(path, sheet)
    raise TableReadError(f"{path}: unsupported extension {ext!r}")


def list_sheets(path):
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()
