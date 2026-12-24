"""Table ingest: read table, tree and log sources into profiled tables and
turn them into row batches with lazily made provenance."""

import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

_SURROGATE = re.compile(r"[\ud800-\udfff]")


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _tool_root():
    for d in Path(__file__).resolve().parents:
        if d.name == "gen":
            return str(d.parent)
    return None


def _load(slug, repo_root):
    mod_name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, mod_name + ".py"))
    existing = sys.modules.get(mod_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def _read_errors(repo_root):
    return (
        _load("tabular-reader", repo_root).TableReadError,
        _load("tree-reader", repo_root).TreeReadError,
        _load("log-reader", repo_root).LogReadError,
    )


def __getattr__(name):
    if name == "READ_ERRORS":
        return _read_errors(".")
    raise AttributeError(name)


@dataclass
class TableSet:
    profiles: list
    inclusions: list
    tables: list
    where: list
    replaced: list = field(default_factory=list)


def _clean(value):
    if isinstance(value, str):
        return _SURROGATE.subn("\ufffd", value)
    return value, 0


def _clean_table(name, columns, rows, pointers):
    name, n = _clean(name)
    cleaned_columns = []
    for col in columns:
        v, k = _clean(col)
        n += k
        cleaned_columns.append(v)
    first = None
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            v, k = _clean(cell)
            if k:
                n += k
                row[c] = v
                if first is None:
                    first = (r, c)
    for prow in pointers:
        for c, p in enumerate(prow):
            v, k = _clean(p)
            if k:
                n += k
                prow[c] = v
    return name, cleaned_columns, n, first


def _text_where(lines, columns):
    def where(r, c, cell):
        return f"line {lines[r]}, column {columns[c]}", cell
    return where


def _excel_where(lines, columns, sheet):
    def where(r, c, cell):
        return f"row {lines[r]}, column {columns[c]} of sheet {sheet}", cell
    return where


def _tree_where(pointers):
    def where(r, c, cell):
        p = pointers[r][c]
        return ("document root" if p == "" else f"pointer {p}"), cell
    return where


def _log_where(rows, columns, written):
    line_index = columns.index("log_line")

    def where(r, c, cell):
        col = columns[c]
        entry = written[r]
        quote = entry[col] if col in entry else cell
        return f"line {rows[r][line_index]}, field {col}", quote
    return where


def _stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def _read_table_source(path, repo_root):
    reader = _load("tabular-reader", repo_root)
    out = []
    if os.path.splitext(path)[1].lower() == ".xlsx":
        for sheet in reader.list_sheets(path):
            t = reader.read_table(path, sheet)
            name, cols, n, first = _clean_table(
                _get(t, "name"), _get(t, "columns"), _get(t, "rows"), [])
            rows = _get(t, "rows")
            out.append((name, cols, rows,
                        _excel_where(_get(t, "lines"), cols, sheet), n, first))
    else:
        t = reader.read_table(path)
        name, cols, n, first = _clean_table(
            _get(t, "name"), _get(t, "columns"), _get(t, "rows"), [])
        rows = _get(t, "rows")
        out.append((name, cols, rows,
                    _text_where(_get(t, "lines"), cols), n, first))
    return out, 0


def _flat_entries(flat, first_where=None):
    out = []
    for j, ft in enumerate(flat):
        rows = _get(ft, "rows")
        pointers = _get(ft, "pointers")
        name, cols, n, first = _clean_table(
            _get(ft, "name"), _get(ft, "columns"), rows, pointers)
        if j == 0 and first_where is not None:
            where = first_where(rows, cols)
        else:
            where = _tree_where(pointers)
        out.append((name, cols, rows, where, n, first))
    return out


def _read_tree_source(path, repo_root):
    tree = _load("tree-reader", repo_root).read_tree(path)
    flat = _load("tree-flattener", repo_root).flatten(tree, _stem(path))
    return _flat_entries(flat), 0


def _read_log_source(path, repo_root):
    log = _load("log-reader", repo_root).read_log(path)
    written = _get(log, "written")
    n = 0
    for entry in written:
        for key, value in entry.items():
            v, k = _clean(value)
            if k:
                n += k
                entry[key] = v
    flat = _load("tree-flattener", repo_root).flatten(
        _get(log, "records"), _stem(path))
    entries = _flat_entries(
        flat, lambda rows, cols: _log_where(rows, cols, written))
    return entries, n


_READERS = {
    "table": _read_table_source,
    "tree": _read_tree_source,
    "log": _read_log_source,
}


def read_tables(sources, *, repo_root="."):
    result = TableSet(profiles=[], inclusions=[], tables=[], where=[], replaced=[])
    if not sources:
        return result
    read = []  # (source_id, name, columns, rows, where)
    for source in sorted(sources, key=lambda s: _get(s, "source_id")):
        source_id = _get(source, "source_id")
        entries, n = _READERS[_get(source, "kind")](_get(source, "path"), repo_root)
        location = None
        for name, cols, rows, where, k, first in entries:
            n += k
            if location is None and first is not None:
                r, c = first
                location = where(r, c, rows[r][c])[0]
            read.append((source_id, name, cols, rows, where))
        if n:
            result.replaced.append(
                [source_id, n, location if location is not None else "column names"])

    profiler = _load("table-profiler", repo_root)
    seen = set()
    rows_by_table = {}
    for source_id, name, cols, rows, where in read:
        profile = profiler.profile_table(name, source_id, cols, rows)
        own = _get(profile, "name")
        unique = own
        k = 2
        while unique in seen:
            unique = profiler.shorten_name(f"{own}_{k}")
            k += 1
        if unique != own:
            _set(profile, "name", unique)
        seen.add(unique)
        rows_by_table[unique] = rows
        result.profiles.append(profile)
        result.tables.append(
            {"source_id": source_id, "entity": unique, "columns": cols, "rows": rows})
        result.where.append(where)
    result.inclusions = profiler.find_relationships(result.profiles, rows_by_table)
    return result


def _provenance(provenance_cls, entity, source_id, field_names, offset,
                key_indices, table_rows, batch_rows, where):
    for r, row in enumerate(table_rows):
        batch_row = batch_rows[r]
        key = "|".join(batch_row[i] for i in key_indices)
        for c, cell in enumerate(row):
            if cell is None:
                continue
            location, quote = where(r, c, cell)
            yield provenance_cls(
                entity=entity,
                entity_key=key,
                field=field_names[c + offset],
                source_id=source_id,
                location=location,
                quote=quote,
                confidence=1.0,
            )


def table_batches(entity_types, tables, *, repo_root="."):
    loader = _load("record-loader", repo_root)
    batches = []
    for i, entity_type in enumerate(entity_types):
        table = tables.tables[i]
        profile = tables.profiles[i]
        where = tables.where[i]
        fields = _get(entity_type, "fields")
        columns = [_get(f, "name") for f in fields]
        types = [_get(f, "type") for f in fields]
        entity = _get(entity_type, "name")
        table_rows = table["rows"]
        if _get(profile, "primary_key"):
            rows = table_rows
            offset = 0
        else:
            rows = [[str(r + 1)] + row for r, row in enumerate(table_rows)]
            offset = 1
        key_indices = [columns.index(k) for k in _get(entity_type, "primary_key")]
        provenance = _provenance(
            loader.ProvenanceRow, entity, table["source_id"], columns, offset,
            key_indices, table_rows, rows, where)
        batches.append(loader.RowBatch(
            entity=entity,
            columns=columns,
            types=types,
            rows=rows,
            provenance=provenance,
        ))
    return batches
