"""Tabular reader: CSV, TSV and Excel files as tables of text cells."""

import csv
import datetime
import importlib.util
import io
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path


class TableReadError(Exception):
    pass


@dataclass(eq=True)
class Table:
    name: str
    columns: list
    rows: list
    lines: list = field(default_factory=list, compare=False)


# ---------------------------------------------------------------- loading

def _tool_root():
    here = Path(os.path.abspath(__file__)).parent
    for d in [here, *here.parents]:
        if d.name == "gen":
            return d.parent
    return here


def _load_dependency(slug, repo_root):
    modname = slug.replace("-", "_")
    directory = Path(repo_root) / "gen" / slug
    if not directory.is_dir():
        directory = _tool_root() / "gen" / slug
    file_path = os.path.realpath(str(directory / (modname + ".py")))
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file is not None and os.path.realpath(existing_file) == file_path:
        return existing
    spec = importlib.util.spec_from_file_location(modname, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- shaping

def _clean(value):
    if value is None:
        return None
    text = value.strip()
    return text if text else None


def _build(name, rows, lines):
    if not rows:
        raise TableReadError(f"{name}: empty file, no header row")
    header = rows[0]
    data = rows[1:]
    data_lines = lines[1:]
    width = max(len(r) for r in rows)
    columns = []
    counts = {}
    for i in range(width):
        cell = header[i] if i < len(header) else None
        base = cell if cell is not None else f"column_{i + 1}"
        n = counts.get(base, 0) + 1
        counts[base] = n
        columns.append(base if n == 1 else f"{base}_{n}")
    padded = [r + [None] * (width - len(r)) for r in data]
    return Table(name=name, columns=columns, rows=padded, lines=data_lines)


# ---------------------------------------------------------------- delimited

_CANDIDATES = (",", ";", "\t", "|")


def _detect_delimiter(text):
    first = re.split(r"\r\n|\r|\n", text, maxsplit=1)[0]
    counts = {c: 0 for c in _CANDIDATES}
    quoted = False
    for ch in first:
        if ch == '"':
            quoted = not quoted
        elif not quoted and ch in counts:
            counts[ch] += 1
    best = ","
    best_count = 0
    for c in _CANDIDATES:
        if counts[c] > best_count:
            best = c
            best_count = counts[c]
    return best


def _read_delimited(path, ext, repo_root):
    decoder = _load_dependency("text-decoder", repo_root)
    text = decoder.read_text(path)
    delimiter = "\t" if ext == ".tsv" else _detect_delimiter(text)
    csv.field_size_limit(2**31 - 1)
    rows = []
    lines = []
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        start = reader.line_num + 1
        for raw in reader:
            cells = [_clean(c) for c in raw]
            if any(c is not None for c in cells):
                rows.append(cells)
                lines.append(start)
            start = reader.line_num + 1
    except csv.Error as e:
        raise TableReadError(f"{path}: {e}") from None
    return _build(Path(path).stem, rows, lines)


# ---------------------------------------------------------------- excel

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

    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        names = wb.sheetnames
        if sheet is None:
            sheet = names[0]
        if sheet not in names:
            raise TableReadError(f"{path}: no worksheet named {sheet}")
        ws = wb[sheet]
        rows = []
        lines = []
        for number, raw in enumerate(ws.iter_rows(values_only=True), start=1):
            cells = [_clean(_render(v)) for v in raw]
            if any(c is not None for c in cells):
                rows.append(cells)
                lines.append(number)
    finally:
        wb.close()
    return _build(f"{Path(path).stem}.{sheet}", rows, lines)


# ---------------------------------------------------------------- API

def read_table(path, sheet=None, *, repo_root="."):
    ext = Path(path).suffix.lower()
    if ext in (".csv", ".tsv"):
        return _read_delimited(path, ext, repo_root)
    if ext == ".xlsx":
        return _read_excel(path, sheet)
    raise TableReadError(f"{path}: unsupported extension {ext!r}")


def list_sheets(path):
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()
