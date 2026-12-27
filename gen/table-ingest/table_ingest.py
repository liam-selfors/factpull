"""Table ingest: read table, tree and log sources into profiled tables, and
turn tables and entity types into row batches with lazy provenance."""

import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field

_SURROGATE = re.compile("[\ud800-\udfff]")


# ---------------------------------------------------------------- helpers


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, module_name + ".py")
    real = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


READ_ERRORS = (
    _load("tabular-reader", os.getcwd()).TableReadError,
    _load("tree-reader", os.getcwd()).TreeReadError,
    _load("log-reader", os.getcwd()).LogReadError,
)


@dataclass
class TableSet:
    profiles: list
    inclusions: list
    tables: list
    where: list
    replaced: list = field(default_factory=list)


# ---------------------------------------------------------------- cleaning


def _clean(text):
    if text is None:
        return text, 0
    return _SURROGATE.subn("\ufffd", text)


def _clean_rows(rows):
    total = 0
    first = None
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            new, n = _clean(cell)
            if n:
                row[c] = new
                total += n
                if first is None:
                    first = (r, c)
    return total, first


# ---------------------------------------------------------------- locations


def _line_where(lines, columns):
    def where(r, c, cell):
        return f"line {lines[r]}, column {columns[c]}", cell

    return where


def _sheet_where(lines, columns, sheet):
    def where(r, c, cell):
        return f"row {lines[r]}, column {columns[c]} of sheet {sheet}", cell

    return where


def _tree_where(pointers):
    def where(r, c, cell):
        pointer = pointers[r][c]
        if pointer == "":
            return "document root", cell
        return f"pointer {pointer}", cell

    return where


def _log_where(rows, columns, written):
    line_index = columns.index("log_line")

    def where(r, c, cell):
        return (
            f"line {rows[r][line_index]}, field {columns[c]}",
            written[r].get(columns[c], cell),
        )

    return where


# ---------------------------------------------------------------- reading


def _item(name, columns, rows, mode, lines=None, sheet=None, pointers=None, written=None):
    return {
        "name": name,
        "columns": columns,
        "rows": rows,
        "mode": mode,
        "lines": lines,
        "sheet": sheet,
        "pointers": pointers,
        "written": written,
    }


def _read_source(kind, path, stem, ext, repo_root):
    if kind == "table":
        reader = _load("tabular-reader", repo_root)
        if ext.lower() == ".xlsx":
            items = []
            for sheet in reader.list_sheets(path):
                t = reader.read_table(path, sheet, repo_root=repo_root)
                items.append(_item(_get(t, "name"), _get(t, "columns"), _get(t, "rows"),
                                   "sheet", lines=_get(t, "lines"), sheet=sheet))
            return items
        t = reader.read_table(path, repo_root=repo_root)
        return [_item(_get(t, "name"), _get(t, "columns"), _get(t, "rows"),
                      "line", lines=_get(t, "lines"))]
    flattener = _load("tree-flattener", repo_root)
    if kind == "tree":
        tree = _load("tree-reader", repo_root).read_tree(path, repo_root=repo_root)
        flats = flattener.flatten(tree, stem)
        written = None
    else:
        log = _load("log-reader", repo_root).read_log(path, repo_root=repo_root)
        written = _get(log, "written")
        flats = flattener.flatten(_get(log, "records"), stem)
    items = []
    for j, flat in enumerate(flats):
        log_table = written is not None and j == 0
        items.append(_item(_get(flat, "name"), _get(flat, "columns"), _get(flat, "rows"),
                           "log" if log_table else "tree",
                           pointers=_get(flat, "pointers"),
                           written=written if log_table else None))
    return items


def _make_where(item, columns, rows):
    mode = item["mode"]
    if mode == "line":
        return _line_where(item["lines"], columns)
    if mode == "sheet":
        return _sheet_where(item["lines"], columns, item["sheet"])
    if mode == "tree":
        return _tree_where(item["pointers"])
    return _log_where(rows, columns, item["written"])


def read_tables(sources, *, repo_root="."):
    result = TableSet(profiles=[], inclusions=[], tables=[], where=[])
    if not sources:
        return result

    read = []
    for source in sorted(sources, key=lambda s: _get(s, "source_id")):
        source_id = _get(source, "source_id")
        path = _get(source, "path")
        stem, ext = os.path.splitext(os.path.basename(path))
        items = _read_source(_get(source, "kind"), path, stem, ext, repo_root)
        total = 0
        first = None
        for item in items:
            name, n = _clean(item["name"])
            total += n
            columns = []
            for column in item["columns"]:
                column, n = _clean(column)
                columns.append(column)
                total += n
            rows = item["rows"]
            n, cell_at = _clean_rows(rows)
            total += n
            if item["pointers"] is not None:
                n, _ = _clean_rows(item["pointers"])
                total += n
            if item["written"] is not None:
                for entry in item["written"]:
                    for key in entry:
                        entry[key], n = _clean(entry[key])
                        total += n
            where = _make_where(item, columns, rows)
            if first is None and cell_at is not None:
                r, c = cell_at
                first = where(r, c, rows[r][c])[0]
            read.append((source_id, name, columns, rows, where))
        if total:
            result.replaced.append(
                [source_id, total, first if first is not None else "column names"])

    profiler = _load("table-profiler", repo_root)
    used = set()
    rows_by_table = {}
    for source_id, name, columns, rows, where in read:
        profile = profiler.profile_table(name, source_id, columns, rows)
        base = _get(profile, "name")
        unique = base
        k = 2
        while unique in used:
            unique = profiler.shorten_name(f"{base}_{k}")
            k += 1
        _set(profile, "name", unique)
        used.add(unique)
        result.profiles.append(profile)
        result.tables.append(
            {"source_id": source_id, "entity": unique, "columns": columns, "rows": rows})
        result.where.append(where)
        rows_by_table[unique] = rows
    result.inclusions = profiler.find_relationships(result.profiles, rows_by_table)
    return result


# ---------------------------------------------------------------- batches


@dataclass
class _Entity:
    name: str
    names: list
    types: list
    primary_key: list
    key_index: list
    has_pk: bool
    rows: list
    table: dict
    where: object
    suffixes: dict = field(default_factory=dict)
    shown: dict = field(default_factory=dict)


def _fits(loader, text, logical_type):
    try:
        converted = loader.convert(text, logical_type)
    except loader.LoadError:
        return False
    bits = {"integer": 31, "bigint": 63}.get(logical_type.split("(")[0])
    return bits is None or -(2 ** bits) <= converted < 2 ** bits


def _shown_value(loader, raw, compared, logical_type):
    text = str(raw)
    if logical_type.split("(")[0] == "string":
        if logical_type == "string" or len(text) <= int(logical_type[7:-1]):
            return text
        return None
    for candidate in (compared, text):
        if _fits(loader, candidate, logical_type):
            return candidate
    return None


def _provenance(loader, ent, batch_rows, offset):
    source_id = ent.table["source_id"]
    for r, row in enumerate(ent.table["rows"]):
        key = "|".join(batch_rows[r][j] for j in ent.key_index)
        for c, cell in enumerate(row):
            if cell is not None:
                location, quote = ent.where(r, c, cell)
                yield loader.ProvenanceRow(
                    entity=ent.name,
                    entity_key=key,
                    field=ent.names[c + offset],
                    source_id=source_id,
                    location=location + ent.suffixes.get((r, c), ""),
                    quote=quote,
                    confidence=1.0,
                )


def table_batches(entity_types, tables, *, corrections=(), outcomes=None, repo_root="."):
    loader = _load("record-loader", repo_root)
    detector = _load("discrepancy-detector", repo_root)
    ledger = _load("fact-ledger", repo_root)

    def value(text):
        return detector.canonical(ledger.normalize(str(text)))

    ents = []
    for i, et in enumerate(entity_types):
        fields = _get(et, "fields")
        names = [_get(f, "name") for f in fields]
        primary_key = list(_get(et, "primary_key"))
        table = tables.tables[i]
        has_pk = bool(_get(tables.profiles[i], "primary_key"))
        if has_pk:
            rows = table["rows"]
        else:
            rows = [[str(n)] + row for n, row in enumerate(table["rows"], 1)]
        ents.append(_Entity(
            name=_get(et, "name"),
            names=names,
            types=[_get(f, "type") for f in fields],
            primary_key=primary_key,
            key_index=[names.index(k) for k in primary_key],
            has_pk=has_pk,
            rows=rows,
            table=table,
            where=tables.where[i],
        ))

    by_name = {ent.name: i for i, ent in enumerate(ents)}
    row_keys = {}
    results = [None] * len(corrections)
    groups = {}
    for k, correction in enumerate(corrections):
        target = _get(correction, "target")
        i = by_name.get(_get(target, "table"))
        column = _get(target, "column")
        row = None
        if i is not None and ents[i].has_pk and column in ents[i].names:
            if i not in row_keys:
                ent = ents[i]
                row_keys[i] = {
                    "|".join(r[j] for j in ent.key_index): n for n, r in enumerate(ent.rows)}
            row = row_keys[i].get(_get(target, "row_key"))
        if row is None:
            results[k] = ("not_applied", "statement_gone")
            continue
        groups.setdefault((i, row, column), []).append(k)

    for (i, r, column), ks in groups.items():
        ent = ents[i]
        ci = ent.names.index(column)
        cell_value = value(ent.rows[r][ci])
        if len({value(_get(corrections[k], "value")) for k in ks}) > 1:
            for k in ks:
                results[k] = ("disputed", None)
            continue
        for k in ks:
            correction = corrections[k]
            raw = _get(correction, "value")
            compared = value(raw)
            logical_type = ent.types[ci]
            if column in ent.primary_key:
                results[k] = ("not_applied", "key_column")
                continue
            shown = _shown_value(loader, raw, compared, logical_type)
            if shown is None:
                results[k] = ("not_applied", f"does not fit {logical_type}")
            elif cell_value == value(_get(_get(correction, "target"), "stated_value")):
                ent.shown.setdefault((r, ci), shown)
                ent.suffixes.setdefault(
                    (r, ci),
                    f"; corrected {_get(correction, 'correction_id')} by "
                    f"{_get(correction, 'actor')} at {_get(correction, 'at')}")
                results[k] = ("applied", None)
            elif cell_value == compared:
                results[k] = ("not_applied", "source_now_agrees")
            else:
                results[k] = ("not_applied", f"source_now_states {cell_value}")

    batches = []
    for ent in ents:
        rows = ent.rows
        if ent.shown:
            rows = list(rows)
            for (r, ci), shown in ent.shown.items():
                rows[r] = list(rows[r])
                rows[r][ci] = shown
        offset = 0 if ent.has_pk else 1
        batches.append(loader.RowBatch(
            entity=ent.name,
            columns=ent.names,
            types=ent.types,
            rows=rows,
            provenance=_provenance(loader, ent, rows, offset),
        ))

    if outcomes is not None:
        for correction, (status, reason) in zip(corrections, results):
            outcomes.append({
                "correction_id": _get(correction, "correction_id"),
                "status": status,
                "reason": reason,
            })
    return batches
