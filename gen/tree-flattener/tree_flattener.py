"""Tree Flattener: turns one JSON-shaped tree into flat tables with pointers."""

from dataclasses import dataclass


@dataclass(eq=True)
class FlatTable:
    name: str
    columns: list
    rows: list
    pointers: list


def _esc(key):
    return str(key).replace("~", "~0").replace("/", "~1")


def _cell_text(value):
    if isinstance(value, str):
        text = value.strip()
        return text if text else None
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value is None:
        return None
    return str(value)


def _collect_list_paths(obj, path, found):
    for key, val in obj.items():
        p = path + (key,)
        if isinstance(val, list):
            found.add(p)
        elif isinstance(val, dict):
            _collect_list_paths(val, p, found)


def _build(name, records, parent_name):
    # records: list of (record, pointer, parent_key, parent_pointer)
    list_paths = set()
    for rec, _ptr, _pk, _pp in records:
        if isinstance(rec, dict):
            _collect_list_paths(rec, (), list_paths)
        elif isinstance(rec, list):
            list_paths.add(("value",))

    col_index = {}
    columns = []
    child_order = []
    child_seen = set()
    row_cells = []
    row_children = []

    for rec, ptr, _pk, _pp in records:
        cells = {}
        kids = {}

        def visit(p, val, vp):
            if p in list_paths:
                if isinstance(val, list):
                    elems = [(e, vp + "/" + str(j)) for j, e in enumerate(val)]
                elif val is None:
                    elems = []
                else:
                    elems = [(val, vp)]
                kids[p] = elems
                if p not in child_seen:
                    child_seen.add(p)
                    child_order.append(p)
            elif isinstance(val, dict):
                for k, v in val.items():
                    visit(p + (k,), v, vp + "/" + _esc(k))
            else:
                col = ".".join(str(k) for k in p)
                if col not in col_index:
                    col_index[col] = len(columns)
                    columns.append(col)
                text = _cell_text(val)
                cells[col] = (text, vp if text is not None else None)

        if isinstance(rec, dict):
            for k, v in rec.items():
                visit((k,), v, ptr + "/" + _esc(k))
        else:
            visit(("value",), rec, ptr)
        row_cells.append(cells)
        row_children.append(kids)

    rows = [[c.get(col, (None, None))[0] for col in columns] for c in row_cells]
    pointers = [[c.get(col, (None, None))[1] for col in columns] for c in row_cells]

    has_children = any(
        kids.get(p) for kids in row_children for p in child_order
    )
    needs_key = parent_name is not None or has_children

    id_idx = None
    for i, col in enumerate(columns):
        if col in ("id", "@id"):
            vals = [r[i] for r in rows]
            if all(v is not None for v in vals) and len(set(vals)) == len(vals):
                id_idx = i
                break

    if id_idx is not None:
        key_values = [r[id_idx] for r in rows]
    else:
        key_values = [str(i + 1) for i in range(len(rows))]

    generated = needs_key and id_idx is None
    if generated:
        columns.insert(0, name + "_id")
        for i, (r, p) in enumerate(zip(rows, pointers)):
            r.insert(0, key_values[i])
            p.insert(0, records[i][1])

    if parent_name is not None:
        pos = 1 if generated else 0
        columns.insert(pos, parent_name + "_id")
        for i, (r, p) in enumerate(zip(rows, pointers)):
            r.insert(pos, records[i][2])
            p.insert(pos, records[i][3])

    result = [FlatTable(name=name, columns=columns, rows=rows, pointers=pointers)]

    for path in child_order:
        child_records = []
        for i, kids in enumerate(row_children):
            for elem, eptr in kids.get(path, []):
                child_records.append((elem, eptr, key_values[i], records[i][1]))
        if child_records:
            child_name = name + "." + ".".join(str(k) for k in path)
            result.extend(_build(child_name, child_records, name))

    return result


def flatten(tree, name):
    value = tree
    pointer = ""
    while (
        isinstance(value, dict)
        and len(value) == 1
        and isinstance(next(iter(value.values())), (dict, list))
    ):
        key = next(iter(value))
        value = value[key]
        pointer = pointer + "/" + _esc(key)

    if value is None or (isinstance(value, list) and not value):
        return []
    if isinstance(value, list):
        records = [(e, pointer + "/" + str(i), None, None) for i, e in enumerate(value)]
    else:
        records = [(value, pointer, None, None)]
    return _build(name, records, None)
