"""Table ingest: read table, tree and log sources into profiled tables, and
turn tables and entity types into row batches with lazy provenance."""

import dataclasses
import importlib.util
import os
import re
import sys


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    mod_name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, mod_name + ".py")
    real = os.path.realpath(path)
    existing = sys.modules.get(mod_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


READ_ERRORS = (
    _load("tabular-reader", ".").TableReadError,
    _load("tree-reader", ".").TreeReadError,
    _load("log-reader", ".").LogReadError,
)


@dataclasses.dataclass
class TableSet:
    profiles: list
    inclusions: list
    tables: list
    where: list
    replaced: list = dataclasses.field(default_factory=list)


_SURROGATE = re.compile("[\ud800-\udfff]")


def _clean(value):
    if isinstance(value, str):
        return _SURROGATE.subn("\ufffd", value)
    return value, 0


def _clean_list(items):
    total = 0
    for k, value in enumerate(items):
        new, n = _clean(value)
        if n:
            items[k] = new
            total += n
    return total


def _delimited_where(columns, lines, sheet):
    if sheet is None:
        def where(r, c, cell):
            return f"line {lines[r]}, column {columns[c]}", cell
    else:
        def where(r, c, cell):
            return f"row {lines[r]}, column {columns[c]} of sheet {sheet}", cell
    return where


def _tree_where(pointers):
    def where(r, c, cell):
        p = pointers[r][c]
        return ("document root" if p == "" else f"pointer {p}"), cell
    return where


def _log_where(columns, rows, written):
    line_index = columns.index("log_line")

    def where(r, c, cell):
        name = columns[c]
        w = written[r]
        return f"line {rows[r][line_index]}, field {name}", (w[name] if name in w else cell)
    return where


def _prepare(name, columns, rows, pointers, make_where, state):
    name, n = _clean(name)
    n += _clean_list(columns)
    for prow in pointers:
        n += _clean_list(prow)
    where = make_where()
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            new, k = _clean(cell)
            if k:
                row[c] = new
                n += k
                if state["first"] is None:
                    state["first"] = where(r, c, new)[0]
    state["count"] += n
    return name, where


def read_tables(sources, *, repo_root="."):
    result = TableSet(profiles=[], inclusions=[], tables=[], where=[], replaced=[])
    if not sources:
        return result
    tabular = _load("tabular-reader", repo_root)
    tree_reader = _load("tree-reader", repo_root)
    log_reader = _load("log-reader", repo_root)
    flattener = _load("tree-flattener", repo_root)
    profiler = _load("table-profiler", repo_root)

    raw = []
    for source in sorted(sources, key=lambda s: _get(s, "source_id")):
        source_id = _get(source, "source_id")
        kind = _get(source, "kind")
        path = _get(source, "path")
        stem = os.path.splitext(os.path.basename(path))[0]
        state = {"count": 0, "first": None}
        if kind == "table":
            if os.path.splitext(path)[1].lower() == ".xlsx":
                read = [(tabular.read_table(path, sheet, repo_root=repo_root), sheet)
                        for sheet in tabular.list_sheets(path)]
            else:
                read = [(tabular.read_table(path, repo_root=repo_root), None)]
            for table, sheet in read:
                columns = _get(table, "columns")
                rows = _get(table, "rows")
                lines = _get(table, "lines")
                name, where = _prepare(
                    _get(table, "name"), columns, rows, [],
                    lambda columns=columns, lines=lines, sheet=sheet: _delimited_where(columns, lines, sheet),
                    state)
                raw.append((source_id, name, columns, rows, where))
        elif kind == "tree":
            flats = flattener.flatten(tree_reader.read_tree(path, repo_root=repo_root), stem)
            for flat in flats:
                columns = _get(flat, "columns")
                rows = _get(flat, "rows")
                pointers = _get(flat, "pointers")
                name, where = _prepare(
                    _get(flat, "name"), columns, rows, pointers,
                    lambda pointers=pointers: _tree_where(pointers), state)
                raw.append((source_id, name, columns, rows, where))
        else:
            log = log_reader.read_log(path, repo_root=repo_root)
            written = _get(log, "written")
            for w in written:
                for key in list(w):
                    new, n = _clean(w[key])
                    if n:
                        w[key] = new
                        state["count"] += n
            flats = flattener.flatten(_get(log, "records"), stem)
            for k, flat in enumerate(flats):
                columns = _get(flat, "columns")
                rows = _get(flat, "rows")
                pointers = _get(flat, "pointers")
                if k == 0:
                    make = lambda columns=columns, rows=rows: _log_where(columns, rows, written)
                else:
                    make = lambda pointers=pointers: _tree_where(pointers)
                name, where = _prepare(_get(flat, "name"), columns, rows, pointers, make, state)
                raw.append((source_id, name, columns, rows, where))
        if state["count"]:
            location = state["first"] if state["first"] is not None else "column names"
            result.replaced.append([source_id, state["count"], location])

    used = set()
    rows_by_table = {}
    for source_id, name, columns, rows, where in raw:
        profile = profiler.profile_table(name, source_id, columns, rows)
        own = _get(profile, "name")
        new = own
        k = 2
        while new in used:
            new = profiler.shorten_name(f"{own}_{k}")
            k += 1
        _set(profile, "name", new)
        used.add(new)
        rows_by_table[new] = rows
        result.profiles.append(profile)
        result.tables.append({"source_id": source_id, "entity": new, "columns": columns, "rows": rows})
        result.where.append(where)
    result.inclusions = profiler.find_relationships(result.profiles, rows_by_table)
    return result


def _provenance(row_cls, entity, columns, key_idx, keyrows, offset, source_id, where, marks):
    for r, keyrow in enumerate(keyrows):
        key = "|".join(keyrow[k] for k in key_idx)
        for c in range(offset, len(keyrow)):
            cell = keyrow[c]
            if cell is not None:
                location, quote = where(r, c - offset, cell)
                yield row_cls(entity=entity, entity_key=key, field=columns[c], source_id=source_id,
                              location=location + marks.get((r, c), ""), quote=quote, confidence=1.0)


def table_batches(entity_types, tables, *, corrections=(), outcomes=None, repo_root="."):
    loader = _load("record-loader", repo_root)
    specs = []
    for i, entity_type in enumerate(entity_types):
        fields = _get(entity_type, "fields")
        columns = [_get(f, "name") for f in fields]
        index = {n: k for k, n in enumerate(columns)}
        table = tables.tables[i]
        keyed = bool(_get(tables.profiles[i], "primary_key"))
        specs.append({
            "name": _get(entity_type, "name"),
            "columns": columns,
            "types": [_get(f, "type") for f in fields],
            "index": index,
            "key_idx": [index[f] for f in _get(entity_type, "primary_key")],
            "keyed": keyed,
            "source_id": table["source_id"],
            "source_rows": table["rows"],
            "rows": table["rows"],
            "where": tables.where[i],
            "marks": {},
        })

    results = [None] * len(corrections)
    groups = {}
    by_name = {}
    for i, spec in enumerate(specs):
        by_name.setdefault(spec["name"], i)
    key_maps = {}
    for n, correction in enumerate(corrections):
        target = correction["target"]
        i = by_name.get(target["table"])
        spec = specs[i] if i is not None else None
        if spec is None or not spec["keyed"] or target["column"] not in spec["index"]:
            results[n] = ("not_applied", "statement_gone")
            continue
        if i not in key_maps:
            km = {}
            for r, row in enumerate(spec["source_rows"]):
                km.setdefault("|".join(row[k] for k in spec["key_idx"]), r)
            key_maps[i] = km
        r = key_maps[i].get(target["row_key"])
        if r is None:
            results[n] = ("not_applied", "statement_gone")
            continue
        groups.setdefault((i, r, spec["index"][target["column"]]), []).append(n)

    if groups:
        normalize = _load("fact-ledger", repo_root).normalize
        canonical = _load("discrepancy-detector", repo_root).canonical

        def canon(value):
            return canonical(normalize(str(value)))

        for (i, r, c), members in groups.items():
            values = []
            for n in members:
                value = corrections[n]["value"]
                if value not in values:
                    values.append(value)
            if len(values) > 1:
                for n in members:
                    results[n] = ("disputed", None)
                continue
            spec = specs[i]
            current = canon(spec["source_rows"][r][c])
            for n in members:
                correction = corrections[n]
                if current == canon(correction["target"]["stated_value"]):
                    if spec["rows"] is spec["source_rows"]:
                        spec["rows"] = list(spec["source_rows"])
                    if spec["rows"][r] is spec["source_rows"][r]:
                        spec["rows"][r] = list(spec["source_rows"][r])
                    spec["rows"][r][c] = correction["value"]
                    spec["marks"][(r, c)] = spec["marks"].get((r, c), "") + (
                        f"; corrected {correction['correction_id']} by {correction['actor']}"
                        f" at {correction['at']}")
                    results[n] = ("applied", None)
                elif current == canon(correction["value"]):
                    results[n] = ("not_applied", "source_now_agrees")
                else:
                    results[n] = ("not_applied", f"source_now_states {current}")

    if outcomes is not None:
        for n, correction in enumerate(corrections):
            status, reason = results[n]
            outcomes.append({"correction_id": correction["correction_id"], "status": status, "reason": reason})

    batches = []
    for spec in specs:
        if spec["keyed"]:
            rows = spec["rows"]
            keyrows = spec["source_rows"]
            offset = 0
        else:
            rows = [[str(r + 1)] + row for r, row in enumerate(spec["source_rows"])]
            keyrows = rows
            offset = 1
        batches.append(loader.RowBatch(
            entity=spec["name"],
            columns=spec["columns"],
            types=spec["types"],
            rows=rows,
            provenance=_provenance(loader.ProvenanceRow, spec["name"], spec["columns"], spec["key_idx"],
                                   keyrows, offset, spec["source_id"], spec["where"], spec["marks"]),
        ))
    return batches
