"""Table ingest: read table, tree and log sources into profiled tables and
turn them, with the model's entity types, into row batches with lazy
provenance."""

import importlib.util
import os
import sys
from dataclasses import dataclass


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        root = _tool_root()
        if root is not None:
            directory = os.path.join(root, "gen", slug)
    path = os.path.join(directory, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def __getattr__(attr):
    if attr == "READ_ERRORS":
        repo_root = os.getcwd()
        return (
            _get(_load("tabular-reader", repo_root), "TableReadError"),
            _get(_load("tree-reader", repo_root), "TreeReadError"),
            _get(_load("log-reader", repo_root), "LogReadError"),
        )
    raise AttributeError(f"module {__name__!r} has no attribute {attr!r}")


# ---------------------------------------------------------------------------
# TableSet
# ---------------------------------------------------------------------------

@dataclass
class TableSet:
    profiles: list
    inclusions: list
    tables: list
    where: list


# ---------------------------------------------------------------------------
# Locations
# ---------------------------------------------------------------------------

def _delimited_where(columns, lines):
    def where(r, c, cell):
        return f"line {lines[r]}, column {columns[c]}", cell
    return where


def _excel_where(columns, lines, sheet):
    def where(r, c, cell):
        return f"row {lines[r]}, column {columns[c]} of sheet {sheet}", cell
    return where


def _tree_where(pointers):
    def where(r, c, cell):
        p = pointers[r][c]
        if p == "":
            return "document root", cell
        return f"pointer {p}", cell
    return where


def _log_where(columns, rows, written):
    line_index = columns.index("log_line")

    def where(r, c, cell):
        name = columns[c]
        w = written[r]
        quote = w[name] if name in w else cell
        return f"line {rows[r][line_index]}, field {name}", quote
    return where


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def _stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def read_tables(sources, *, repo_root="."):
    if not sources:
        return TableSet(profiles=[], inclusions=[], tables=[], where=[])

    tabular = _load("tabular-reader", repo_root)
    tree_reader = _load("tree-reader", repo_root)
    log_reader = _load("log-reader", repo_root)
    flattener = _load("tree-flattener", repo_root)
    profiler = _load("table-profiler", repo_root)

    read = []  # (source_id, name, columns, rows, where)
    for source in sorted(sources, key=lambda s: _get(s, "source_id")):
        source_id = _get(source, "source_id")
        kind = _get(source, "kind")
        path = _get(source, "path")
        if kind == "table":
            if os.path.splitext(path)[1].lower() == ".xlsx":
                for sheet in _get(tabular, "list_sheets")(path):
                    t = _get(tabular, "read_table")(path, sheet)
                    columns = _get(t, "columns")
                    read.append((source_id, _get(t, "name"), columns, _get(t, "rows"),
                                 _excel_where(columns, _get(t, "lines"), sheet)))
            else:
                t = _get(tabular, "read_table")(path)
                columns = _get(t, "columns")
                read.append((source_id, _get(t, "name"), columns, _get(t, "rows"),
                             _delimited_where(columns, _get(t, "lines"))))
        elif kind == "tree":
            tree = _get(tree_reader, "read_tree")(path)
            for ft in _get(flattener, "flatten")(tree, _stem(path)):
                read.append((source_id, _get(ft, "name"), _get(ft, "columns"),
                             _get(ft, "rows"), _tree_where(_get(ft, "pointers"))))
        else:
            log = _get(log_reader, "read_log")(path)
            flat = _get(flattener, "flatten")(_get(log, "records"), _stem(path))
            for k, ft in enumerate(flat):
                columns = _get(ft, "columns")
                rows = _get(ft, "rows")
                if k == 0:
                    where = _log_where(columns, rows, _get(log, "written"))
                else:
                    where = _tree_where(_get(ft, "pointers"))
                read.append((source_id, _get(ft, "name"), columns, rows, where))

    profile_table = _get(profiler, "profile_table")
    shorten_name = _get(profiler, "shorten_name")
    profiles = []
    tables = []
    wheres = []
    used = set()
    rows_by_table = {}
    for source_id, name, columns, rows, where in read:
        profile = profile_table(name, source_id, columns, rows)
        pname = _get(profile, "name")
        if pname in used:
            n = 2
            candidate = shorten_name(f"{pname}_{n}")
            while candidate in used:
                n += 1
                candidate = shorten_name(f"{pname}_{n}")
            pname = candidate
            _set(profile, "name", pname)
        used.add(pname)
        profiles.append(profile)
        tables.append({"source_id": source_id, "entity": pname,
                       "columns": columns, "rows": rows})
        wheres.append(where)
        rows_by_table[pname] = rows

    inclusions = _get(profiler, "find_relationships")(profiles, rows_by_table)
    return TableSet(profiles=profiles, inclusions=inclusions, tables=tables, where=wheres)


# ---------------------------------------------------------------------------
# Rows and provenance
# ---------------------------------------------------------------------------

def _provenance(provenance_row, entity, key_indexes, columns, offset,
                table_rows, batch_rows, source_id, where):
    for r, row in enumerate(table_rows):
        out = batch_rows[r]
        key = "|".join(out[k] for k in key_indexes)
        for c, cell in enumerate(row):
            if cell is None:
                continue
            location, quote = where(r, c, cell)
            yield provenance_row(
                entity=entity,
                entity_key=key,
                field=columns[c + offset],
                source_id=source_id,
                location=location,
                quote=quote,
                confidence=1.0,
            )


def table_batches(entity_types, tables, *, repo_root="."):
    loader = _load("record-loader", repo_root)
    row_batch = _get(loader, "RowBatch")
    provenance_row = _get(loader, "ProvenanceRow")

    batches = []
    for i, entity_type in enumerate(entity_types):
        table = _get(tables, "tables")[i]
        profile = _get(tables, "profiles")[i]
        where = _get(tables, "where")[i]
        entity = _get(entity_type, "name")
        fields = _get(entity_type, "fields")
        columns = [_get(f, "name") for f in fields]
        types = [_get(f, "type") for f in fields]
        table_rows = table["rows"]
        if _get(profile, "primary_key"):
            offset = 0
            rows = table_rows
        else:
            offset = 1
            rows = [[str(r + 1)] + list(row) for r, row in enumerate(table_rows)]
        key_indexes = [columns.index(k) for k in _get(entity_type, "primary_key")]
        provenance = _provenance(provenance_row, entity, key_indexes, columns, offset,
                                 table_rows, rows, table["source_id"], where)
        batches.append(row_batch(entity=entity, columns=columns, types=types,
                                 rows=rows, provenance=provenance))
    return batches
