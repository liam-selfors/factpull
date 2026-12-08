# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `record_loader.py`.

```
class RowBatch
class ProvenanceRow
convert(text: str | None, logical_type: str) -> object
load(target: str, duckdb_path: str, postgres_url: str, schema: str, batches: list[RowBatch], *, repo_root: str = ".") -> dict[str, int]
PROVENANCE_TABLE = "factpull_provenance"
class LoadError(Exception)
```

`record_loader.py` defines and exports two dataclasses (`eq=True`),
built by keyword with fields in the order of `interface/data/RowBatch.md`:
`RowBatch(entity: str, columns: list[str], types: list[str], rows:
list[list[str | None]], provenance: list[ProvenanceRow])` and
`ProvenanceRow(entity: str, entity_key: str, field: str, source_id: str,
location: str, quote: str, confidence: float)`. `load` returns the number of rows
inserted per entity, plus the key `factpull_provenance`.

## Conversion

`convert` returns `None` for `None`, and otherwise, by the logical
type's name (parameters ignored):

- `boolean`: `True` for `true`, `yes`; `False` for `false`, `no`
  (case-insensitive);
- `smallint`, `integer`, `bigint`: `int(text)`;
- `decimal`: `decimal.Decimal(text)`; `float32`, `float64`: `float(text)`;
- `date`: `datetime.date.fromisoformat(text)`;
- `timestamp`, `timestamp_tz`: `datetime.datetime.fromisoformat`, after
  replacing a trailing `Z` with `+00:00` and a space between date and
  time with `T`;
- anything else (`string`, `string(n)`, `json`, …): the text unchanged.

A value that cannot be converted raises `LoadError` whose message
contains the text and the type.

## Loading

For each batch, in order: delete every row of `<schema>.<entity>` (so a
rebuild replaces the previous load) and insert the batch's rows, each
cell converted by its column's type. Then delete every row of
`<schema>.factpull_provenance` and insert every batch's provenance rows.
`factpull_provenance` is created by `load` when it does not exist, with
columns `entity varchar`, `entity_key varchar`, `field varchar`,
`source_id varchar`, `location varchar`, `quote varchar`, `confidence
double`. Identifiers are double-quoted.

For `duckdb`, `load` connects to `duckdb_path`; for `postgres`, to
`postgres_url`. A failure to connect or any database error raises
`LoadError` whose message contains the database's message; the
transaction is rolled back.
