"""Tabular Reader: reads CSV, TSV and Excel files into tables of text cells."""

import csv
import datetime
import io
import os
from dataclasses import dataclass, field

import openpyxl


class TableReadError(Exception):
    """Raised when a tabular file cannot be read."""


@dataclass(eq=True)
class Table:
    name: str
    columns: list
    rows: list
    lines: list = field(default_factory=list, compare=False)


_CSV_CANDIDATES = (",", ";", "\t", "|")


def _decode(data):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252")


def _pick_delimiter(text):
    first_line = text.splitlines()[0] if text else ""
    counts = {d: 0 for d in _CSV_CANDIDATES}
    in_quotes = False
    for ch in first_line:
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


def _clean(cell):
    if cell is None:
        return None
    text = cell.strip()
    return text if text else None


def _build_table(name, raw_rows, path):
    """raw_rows: list of (line_number, cleaned cells) with blank rows already skipped."""
    if not raw_rows:
        raise TableReadError(f"{path}: empty table, no header row")
    header_cells = raw_rows[0][1]
    data = raw_rows[1:]

    width = len(header_cells)
    for _, cells in data:
        if len(cells) > width:
            width = len(cells)

    columns = []
    seen = {}
    for i, cell in enumerate(header_cells):
        base = cell if cell is not None else f"column_{i + 1}"
        if base in seen:
            seen[base] += 1
            columns.append(f"{base}_{seen[base]}")
        else:
            seen[base] = 1
            columns.append(base)
    for i in range(len(header_cells), width):
        columns.append(f"column_{i + 1}")

    rows = []
    lines = []
    for line, cells in data:
        if len(cells) < width:
            cells = cells + [None] * (width - len(cells))
        rows.append(cells)
        lines.append(line)
    return Table(name=name, columns=columns, rows=rows, lines=lines)


def _read_delimited(path, ext):
    with open(path, "rb") as fh:
        text = _decode(fh.read())
    delimiter = "\t" if ext == ".tsv" else _pick_delimiter(text)
    csv.field_size_limit(2**31 - 1)
    raw_rows = []
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        previous = 0
        for row in reader:
            start = previous + 1
            previous = reader.line_num
            cells = [_clean(c) for c in row]
            if all(c is None for c in cells):
                continue
            raw_rows.append((start, cells))
    except csv.Error as exc:
        raise TableReadError(f"{path}: {exc}") from exc
    name = os.path.splitext(os.path.basename(path))[0]
    return _build_table(name, raw_rows, path)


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
        sheet_name = names[0] if sheet is None else sheet
        if sheet_name not in names:
            raise TableReadError(f"{path}: no worksheet named {sheet_name}")
        ws = wb[sheet_name]
        raw_rows = []
        for number, row in enumerate(ws.iter_rows(values_only=True), start=1):
            cells = [_clean(_render(v)) for v in row]
            if all(c is None for c in cells):
                continue
            raw_rows.append((number, cells))
    finally:
        wb.close()
    stem = os.path.splitext(os.path.basename(path))[0]
    return _build_table(f"{stem}.{sheet_name}", raw_rows, path)


def read_table(path, sheet=None):
    ext = os.path.splitext(str(path))[1].lower()
    if ext in (".csv", ".tsv"):
        return _read_delimited(str(path), ext)
    if ext == ".xlsx":
        return _read_excel(str(path), sheet)
    raise TableReadError(f"{path}: unsupported file extension {ext!r}")


def list_sheets(path):
    wb = openpyxl.load_workbook(str(path), read_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()
