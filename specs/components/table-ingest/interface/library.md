# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `table_ingest.py`.

```
read_tables(sources: list[Source], *, repo_root: str = ".") -> TableSet
table_batches(entity_types: list[EntityType], tables: TableSet, *, corrections: list[dict] = (),
              outcomes: list | None = None, repo_root: str = ".") -> list[RowBatch]
READ_ERRORS: tuple[type, ...]
class TableSet
```

`Source` and `EntityType` are `fp-records`'; `TableProfile` and
`Inclusion` are `table-profiler`'s; `RowBatch` and `ProvenanceRow` are
`record-loader`'s; all reached through dependency loading with
`repo_root`. `READ_ERRORS` is `(TableReadError, TreeReadError,
LogReadError)`, the classes of `tabular-reader`, `tree-reader` and
`log-reader`, which `read_tables` lets propagate unchanged.

`TableSet` is a dataclass with fields `profiles: list[TableProfile]`,
`inclusions: list[Inclusion]`, `tables: list[dict]`, `where: list` and
`replaced: list` (default an empty list).
Index `i` of each list is the `i`-th table in *table order*. `tables[i]`
is `{"source_id", "entity", "columns", "rows"}`: the table's source id,
its profile's name, and its column names and rows as read. `where[i]` is
a function `(row index, column index, cell) -> (location, quote)` for
the table, used by `table_batches`.

## Reading

`read_tables` reads `sources` (each of kind `table`, `tree` or `log`) in
`source_id` order, a source's tables in the order its reader returns
them; this is the table order.

- `table`: `tabular-reader` `read_table(path, repo_root=repo_root)` for `.csv` and `.tsv`;
  for `.xlsx` (the file name's last extension, compared
  case-insensitively), `read_table(path, sheet, repo_root=repo_root)` for each name of
  `list_sheets(path)`.
- `tree`: `tree-flattener` `flatten(tree-reader read_tree(path, repo_root=repo_root), <file
  name without its last extension>)`; each `FlatTable` is a table with
  its `name`, `columns` and `rows`.
- `log`: `tree-flattener` `flatten(log-reader read_log(path, repo_root=repo_root).records,
  <file name without its last extension>)`, the same way.

Each table a reader gives is cleaned (D13) before it is profiled: every
code point from `"\ud800"` to `"\udfff"` (a lone surrogate, which a JSON
`\ud83d` escape or a reader's `surrogateescape` decoding leaves, and
which UTF-8 cannot encode) in its name, its column names, its cells, a
tree table's `pointers` and a log's `written` values is replaced by
U+FFFD. A `str` without one is unchanged. For each source with any
replaced, `[source_id, <n>, <location>]` is appended to `replaced`, in
table order: `<n>` the number replaced over all its tables, and
`<location>` the location `where` gives (below) for the first cell, in
table, row then column order, that held one, or `column names` when
only names or pointers did.

Then `table-profiler` `profile_table(table.name, source_id,
table.columns, table.rows)` per table, in table order. When a profile's
name repeats an earlier one, `_2`, `_3`, … is appended to the profile's
own name and the result passed through `table-profiler`
`shorten_name`, until it is unique. `inclusions` is
`find_relationships(profiles, rows_by_table)` with each table's rows
under its profile's name. With no source, the result is empty and
nothing is read or called.

## Rows and provenance

`table_batches(entity_types, tables)` returns one `RowBatch` per entity
type, pairing `entity_types[i]` with the `i`-th table; it has the
entity's field names as `columns`, their types as `types`, and one row
per table row: the table's cells in column order, preceded by the
1-based row number as text when the table's profile has no
`primary_key` (the model gave the entity a surrogate key). When the profile has a `primary_key`, the batch's `rows` is the table's
own `rows` list, not a copy, so a large table is held once. For each
non-`None` cell there is one `ProvenanceRow`, made lazily: the batch's
`provenance` is a generator that yields them in row order, then column
order. Each has `entity` the entity name; `entity_key` the row's
values of the entity type's `primary_key` fields joined by `|`; `field` the cell's field name (a
surrogate key comes first, so cell `c` is field `c + 1` then);
`source_id` the table's; `confidence` `1.0`; and `location` and `quote`
from `where`:

- delimited text: `line <n>, column <source_name>`; Excel:
  `row <n>, column <source_name> of sheet <sheet>`; `<n>` the row's entry
  in the table's `lines` (the file's own line or worksheet row, so skipped
  blank lines do not shift it); `quote` the cell text.
- a tree table: `pointer <p>`, `<p>` the cell's pointer in the
  `FlatTable` (`pointer /data/0/items/1/sku`), or `document root` when
  that pointer is the empty string; `quote` the cell text.
- the first table of a log source: `line <n>, field <source_name>`, `<n>`
  the row's `log_line` cell, and `quote` row `i`'s entry in the
  `LogRead`'s `written` under the column's name when it has one, else
  the cell text (`30/Mar/2001:09:19:58 -0600` for a `time` cell
  `2001-03-30T09:19:58-06:00`); its other tables are tree tables.

## Corrected cells

`corrections` are `correction-ledger` records in force whose target's
`kind` is `cell`: dicts `{"correction_id", "at", "action", "actor",
"note", "verb", "target", "value"}` whose `target` is `{"kind": "cell",
"source_id", "table", "row_key", "column", "stated_value"}`. The target
names a cell by `table` (the entity type's `name`), `row_key` (the row's
`entity_key`, as in its provenance rows above) and `column` (a field
name of that entity type). Only entity types whose
table's profile has a `primary_key` can be named; for others a
correction is `not_applied` with reason `statement_gone`. A value is
`canonical(normalize(str(cell)))` (`discrepancy-detector`, `fact-ledger`).

For each named cell with corrections:

- two or more corrections whose `value`s, written as values, differ:
  none applies, and each is `disputed`;
- else, when `column` is one of the entity type's `primary_key` fields:
  `not_applied`, reason `key_column`, since rows are named by it;
- else, when the correction's value does not fit the field's type:
  `not_applied`, reason `does not fit <type>`, so one correction can't
  make every load fail. What the cell would show is, for a field of type
  `string` or `string(n)`, the value as the person wrote it, which fits
  with at most `n` characters; for any other type, the first that fits of
  the value written as above (`1,000` as `1000`) and as the person wrote
  it, where one fits when `record-loader` `convert(<it>, <type>)` raises
  no `LoadError` and, for `integer` and `bigint`, the number is within 32
  and 64 signed bits;
- else, when the cell's value equals the target's `stated_value`, the
  cell shows that (the table's rows are
  copied before any change, so the source's rows are never changed),
  its provenance row keeps its `quote` and has `location` `<location>;
  corrected <correction_id> by <actor> at <at>`, and the correction is
  `applied`;
- else it is `not_applied`, reason `source_now_agrees` when the cell
  equals the correction's `value`, else `source_now_states <value>`.

A correction whose row key no longer names a row of its table, or whose
table or field is gone, is `not_applied`, reason `statement_gone`:
nothing else is changed in its place. When `outcomes` is a list, one
`{"correction_id", "status", "reason"}` is appended per correction, in
the order given (`reason` `None` when applied or disputed).
