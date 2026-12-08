"""Tabular Reader: reads CSV, TSV and Excel files into tables of text cells."""

import csv
import datetime
import io
import os
from dataclasses import dataclass


class TableReadError(Exception):
    pass


@dataclass(eq=True)
class Table:
    name: str
    columns: list
    rows: list


_CSV_CANDIDATES = (",", ";", "\t", "|")


def _extension(path):
    return os.path.splitext(os.path.basename(path))[1].lower()


def _stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def _clean(value):
    if value is None:
        return None
    value = value.strip()
    return value if value else None


def _decode(data):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252")


def _detect_delimiter(text):
    first = text.splitlines()[0] if text else ""
    counts = {d: 0 for d in _CSV_CANDIDATES}
    in_quotes = False
    for ch in first:
        if ch == '"':
            in_quotes = not in_quotes
        elif not in_quotes and ch in counts:
            counts[ch] += 1
    best = ","
    best_count = 0
    for d in _CSV_CANDIDATES:
        if counts[d] > best_count:
            best = d
            best_count = counts[d]
    return best


def _build(name, rows):
    if not rows:
        raise TableReadError("file is empty: no header row")
    header_raw = rows[0]
    data = rows[1:]
    width = max(len(r) for r in rows)
    header_raw = list(header_raw) + [None] * (width - len(header_raw))
    columns = []
    seen = {}
    for i, cell in enumerate(header_raw, start=1):
        base = cell if cell is not None else "column_%d" % i
        if base in seen:
            seen[base] += 1
            columns.append("%s_%d" % (base, seen[base]))
        else:
            seen[base] = 1
            columns.append(base)
    out_rows = [list(r) + [None] * (width - len(r)) for r in data]
    return Table(name=name, columns=columns, rows=out_rows)


def _read_delimited(path, ext):
    with open(path, "rb") as fh:
        text = _decode(fh.read())
    delimiter = "\t" if ext == ".tsv" else _detect_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    rows = []
    for raw in reader:
        cells = [_clean(c) for c in raw]
        if all(c is None for c in cells):
            continue
        rows.append(cells)
    return _build(_stem(path), rows)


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
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet is None:
            sheet = wb.sheetnames[0]
        if sheet not in wb.sheetnames:
            raise TableReadError("sheet not found: %s" % sheet)
        ws = wb[sheet]
        rows = []
        for raw in ws.iter_rows(values_only=True):
            cells = [_clean(_render(v)) for v in raw]
            if all(c is None for c in cells):
                continue
            rows.append(cells)
    finally:
        wb.close()
    return _build("%s.%s" % (_stem(path), sheet), rows)


def read_table(path, sheet=None):
    ext = _extension(path)
    if ext in (".csv", ".tsv"):
        return _read_delimited(path, ext)
    if ext == ".xlsx":
        return _read_excel(path, sheet)
    raise TableReadError("unsupported file extension: %s" % ext)


def list_sheets(path):
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()
