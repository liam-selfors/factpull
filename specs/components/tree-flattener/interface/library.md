# Library

One module file, `tree_flattener.py`.

```
class FlatTable
flatten(tree: object, name: str) -> list[FlatTable]
```

`FlatTable` is a dataclass (`eq=True`) defined in this module, with the
fields of `interface/data/FlatTable.md` (`name: str`, `columns:
list[str]`, `rows: list[list[str | None]]`, `pointers: list[list[str |
None]]`), built by keyword.

## Records of the top table

Start at `tree` with pointer `""`. While the value is a `dict` with
exactly one key and that key's value is a `dict` or a `list`, move to
that value and append the key to the pointer. Then:

- `None` or an empty `list`: `flatten` returns `[]`.
- A `list`: its elements are the records, element `i` at pointer
  `<p>/<i>`.
- Anything else: the value is the one record, at pointer `<p>`.

The top table is named `name`.

## Building a table

A table has a name and a list of records, each with its pointer; a child
table also has, per record, its parent row's key value and the parent
record's pointer.

1. **Records.** A record that is not a `dict` is treated as
   `{"value": record}`, and its `value` cell's pointer is the record's
   own pointer.
2. **List paths.** Walk each record depth-first in each `dict`'s insertion order (never
   sorted), going into
   `dict` values. A *path* is the list of keys from the record to a value.
   A path is a *list path* when its value is a `list` in any record of
   the table.
3. **Cells.** Walk each record again. At a list path, the value is the
   path's elements: a `list` as it is, `None` as no elements, anything
   else as a one-element list whose element's pointer is the path's own
   pointer. Otherwise a `dict` is walked into (an empty `dict` adds
   nothing), and any other value is a cell of the column named by the
   path's keys joined with `.`: a `str` stripped of surrounding whitespace
   (`None` when that is empty), `True` as `"true"`, `False` as `"false"`,
   `None` as `None`. A cell's pointer is the record's pointer followed by
   `/<key>` per key of its path, escaped, or `None` when the cell is
   `None`. Columns are ordered by first appearance: record order, then
   walk order. A row has `None` for every column its record lacks.
4. **Child tables.** Each list path, in order of first appearance, gives a
   child table named `<table name>.<path keys joined with .>`, whose
   records are the elements of that path in each row, in row order then
   element order, an element of a `list` at pointer `<path pointer>/<j>`
   (`j` its 0-based index) and a single value at the path's own pointer,
   as step 3 states. A child
   table without records is left out.
5. **Key.** A table *needs a key* when it is a child table or has a child
   table. Its *id column* is its first column named `id` or `@id` whose
   cells are all non-`None` and all different, if any. When a table
   needs a key and has no id column, a column `<table name>_id` is
   inserted first, holding each row's 1-based row number as text, with
   the row's record pointer as its pointer. A row's *key value* is its id
   column cell, or else that row number.
6. **Link.** A child table gets a column `<parent table name>_id`,
   inserted after the generated key column when there is one and first
   otherwise, holding the parent row's key value, with the parent
   record's pointer as its pointer.

## Output order

The top table first, then each table's child tables, depth first, each
child followed by its own children before its next sibling.
