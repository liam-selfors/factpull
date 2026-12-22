# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `record_loader.py`.

```
class RowBatch
class ProvenanceRow
convert(text: str | None, logical_type: str) -> object
load(target: str, duckdb_path: str, postgres_url: str, schema: str, batches: list[RowBatch], *, repo_root: str = ".") -> dict[str, int]
empty_tables(postgres_url: str, schema: str, changed: list[str], tables: list[str], *, repo_root: str = ".") -> list[str]
carry_audit(previous_path: str, next_path: str, *, repo_root: str = ".") -> int
PROVENANCE_TABLE = "factpull_provenance"
class LoadError(Exception)
```

`record_loader.py` defines and exports two dataclasses (`eq=True`),
built by keyword with fields in the order of `interface/data/RowBatch.md`:
`RowBatch(entity: str, columns: list[str], types: list[str], rows:
list[list[str | None]], provenance: list[ProvenanceRow])` and
`ProvenanceRow(entity: str, entity_key: str, field: str, source_id: str,
location: str, quote: str, confidence: float)`. `RowBatch.provenance` is
annotated `Iterable[ProvenanceRow]`. `ProvenanceRow` is
declared with `slots=True`, since a build holds one per loaded cell. `load` returns the number of rows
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

A load replaces every row of the *build's tables*: `<schema>.<entity>`
of each batch, and `<schema>.factpull_provenance`. For `duckdb`, for each
batch, in order: delete every row of `<schema>.<entity>` and insert the
batch's rows, each cell converted by its column's type; then delete every
row of `<schema>.factpull_provenance` and insert every batch's provenance
rows. For `postgres`, all of them are emptied first, in one statement,
and then filled in the same order, as "Loading into PostgreSQL" states.
`factpull_provenance` is created by `load` when it does not exist, with
columns `entity varchar`, `entity_key varchar`, `field varchar`,
`source_id varchar`, `location varchar`, `quote varchar`, `confidence
double`. Identifiers are double-quoted.

For `duckdb`, `load` connects to `duckdb_path` and inserts each table's
rows in bulk, not with parameterized `INSERT` statements: it writes the
rows (converted cells) to a CSV file in a temporary directory created by
`tempfile.TemporaryDirectory()` and removed before `load` returns, then
runs `COPY <table> (<columns>) FROM '<file>' (FORMAT csv, HEADER false,
DELIMITER ',', QUOTE '"', ESCAPE '"', NULL '\N', ALLOW_QUOTED_NULLS false,
AUTO_DETECT false, NEW_LINE '\n', MAX_LINE_SIZE 100000000)`
inside the transaction. Rows are converted and written to the file one
at a time, and each batch's `provenance` is iterated exactly once and
written as it goes, so `load` never holds all converted rows of a table,
or all provenance rows, at once. The provenance count returned is the
number of rows iterated. An exception raised while iterating
`provenance` rolls the transaction back and is raised as `LoadError`
whose message contains the exception's message. The file is written as UTF-8 with rows ended by `\n`; a cell that cannot
be encoded (such as an unpaired surrogate) raises `LoadError`. In that
file a `None` cell is written as `\N` without quotes
and every other cell as its text inside double quotes, with each `"`
doubled; a cell's text is `true` or `false` for a `bool`, `isoformat()`
for a `date`, `isoformat(sep=" ")` for a `datetime`, `repr` for a
`float`, and `str` otherwise. So `None`, the empty string, quotes, commas,
line breaks (`\n`, `\r\n`, `\r`) and cells up to 50 MB all load exactly,
in any row. A table with no rows gets no `COPY`. Every table, whatever its number
of columns, goes through `COPY`; since every non-`None` cell is quoted,
a text cell `\N` loads as that text.
For `postgres`, `load` connects to `postgres_url` and inserts with
parameterized `INSERT` statements.

### Loading into PostgreSQL

dmt declares the model's foreign keys, and PostgreSQL enforces them, so
neither emptying nor filling one table at a time works for tables that
refer to each other. `load` does these steps, all in its one transaction:

1. Create `factpull_provenance` when it does not exist.
2. Refuse foreign keys from outside: when a table that is not one of the
   build's tables, in any schema, has a foreign key to one of them
   (`pg_constraint`, `contype = 'f'`), raise `LoadError` with one
   sentence per such foreign key, in order of schema, table and
   constraint name, joined by a space:
   `table <schema>.<table> refers to <schema>.<build table> (foreign key
   <constraint>), and a build replaces every row of that table; drop the
   foreign key and build again.` Names are written without quotes.
3. For each foreign key of the build's tables that is not deferrable:
   `ALTER TABLE <table> ALTER CONSTRAINT <name> DEFERRABLE INITIALLY
   DEFERRED`. So a table may be filled before the one it refers to, and
   tables may refer to themselves or to each other.
4. Empty all the build's tables with one statement, `TRUNCATE ONLY
   <table>, ONLY <table>, …`, never with `CASCADE`.
5. Insert the rows of each batch, in order, then the provenance rows.
6. `SET CONSTRAINTS ALL IMMEDIATE`, which checks every foreign key now,
   then `ALTER TABLE <table> ALTER CONSTRAINT <name> NOT DEFERRABLE` for
   each one step 3 changed, so the tables are as dmt made them.

A step that fails rolls everything back, so the previous rows stay.

A failure to connect or any database error raises
`LoadError` whose message contains the database's message; the
transaction is rolled back.

## Emptying tables before a model change

`empty_tables` is for PostgreSQL only and is called before a model change
that the rows of the tables `changed` may not survive. `tables` are all
the tables Factpull made, table names without a schema. In one
transaction on `postgres_url`:

1. The *existing tables* are those of `tables`, and
   `factpull_provenance`, that exist in `schema`.
2. When no table of `changed` exists there and holds a row, nothing is
   changed and `[]` is returned.
3. Otherwise refuse foreign keys from any table that is not an existing
   table, as step 2 of "Loading into PostgreSQL" does, with the same
   message.
4. Empty the existing tables with one `TRUNCATE ONLY <table>, ONLY
   <table>, …`, never with `CASCADE`, and return the names of those that
   held a row, without `factpull_provenance`, sorted.

A failure to connect or any database error raises `LoadError` whose
message contains the database's message, and changes nothing.

## Carrying dmt's audit history

DuckDB only. When `previous_path` and `next_path` both have a table
`main.dmt_audit`, insert into `next_path`'s, in one transaction, the
rows of `previous_path`'s (attached read-only, never changed) whose
`invocation_id` it lacks, with the columns both have, by name, in
`started_at` order; return how many. Otherwise, or when `previous_path`
does not exist, change nothing and return `0`. Any database error raises
`LoadError` with the database's message and changes nothing.
