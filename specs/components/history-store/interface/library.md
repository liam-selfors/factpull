# Library

One module file, `history_store.py`.

```
FORMAT = 1
SCHEMA = "factpull_history"
UNTRACKED = ("fact", "observation", "extraction_run", "entity_link", "discrepancy_observation",
             "claim_join", "open_discrepancy", "audit_event", "factpull_provenance")
VOLATILE = {"claim": ("support", "runs", "first_seen", "last_seen"),
            "claim_value": ("observations", "first_seen", "last_seen")}
SURROGATE_DESCRIPTION = "Row number in the source, from 1."
history_path(duckdb_path: str) -> str
check(target: str, duckdb_path: str, postgres_url: str) -> dict | None
record(target: str, duckdb_path: str, postgres_url: str, model_path: str, build: BuildInfo, *, on_table=None) -> HistoryResult
parse_as_of(text: str, tz=None) -> datetime.datetime
open_as_of(target: str, duckdb_path: str, postgres_url: str, at: datetime.datetime) -> AsOf
class BuildInfo
class HistoryResult
class AsOf
class HistoryError(Exception)
class HistoryCheckError(HistoryError)
```

`BuildInfo`, `HistoryResult` and `AsOf` are dataclasses (`eq=True`),
built by keyword, with these fields in this order:

- `BuildInfo(built_at: datetime, factpull: str, config_sha256: str,
  table_sources_changed: bool, other_sources_changed: bool,
  table_entities: list[str], previous_history: bool | None)`. `built_at` is timezone-aware.
  `table_sources_changed` is true when a table, tree or log source is
  new, changed or removed since the last build, `other_sources_changed`
  the same for any other source;
  `table_entities` names the entity types of the table model;
  `previous_history` is the `history` value of the previous build's
  `build.json`, `None` when it has none.
- `HistoryResult(location: str, build_id: int, versions: int, deleted:
  int, tables: list[str], causes: list[str], seconds: float)`: where the
  history is (the file path, or `postgres:factpull_history`), the new
  build's id, how many versions it wrote that are not tombstones, how
  many tombstones, the tables it wrote any row to, versions or tombstones
  (sorted), the build's
  causes, and the call's duration.
- `AsOf(connection: object, at: datetime, starts: datetime, tables:
  list[str], warnings: list[str])`: an open connection whose tables are
  the tracked tables as of `at`, the moment, when history starts (the
  first build's `recorded_at`), the tables it shows (sorted), and the
  warnings for that moment.

`HistoryError` carries a one-line message; `HistoryCheckError` also has
the attributes `table`, `key` and `check`.

## The store

For `duckdb` the history is the file `history_path(duckdb_path)`:
`duckdb_path` with its last extension (from the last `.` after the last
`/`, if any) removed, followed by `.history.duckdb`
(`/w/factpull.duckdb` → `/w/factpull.history.duckdb`; `/w/db` →
`/w/db.history.duckdb`); its tables are in schema `main`. For `postgres`
it is the schema `factpull_history` of the database at `postgres_url`,
and the current tables are in schema `public`. Below, `<h>` is the
history's schema and `<c>` the current tables' schema (for DuckDB, the
current file attached read-only as `cur`, schema `main`). Identifiers are
double-quoted.

Bookkeeping tables (types in DuckDB; in PostgreSQL `VARCHAR` is `text`,
`TIMESTAMPTZ` is `timestamptz`, `DOUBLE` is `double precision`):

- `history_meta(key VARCHAR PRIMARY KEY, value VARCHAR)`, rows `format`
  (`str(FORMAT)`), `created_at` (ISO 8601) and `created_by` (the
  `factpull` of the build that created it).
- `build_log(build_id BIGINT PRIMARY KEY, recorded_at TIMESTAMPTZ,
  factpull VARCHAR, causes VARCHAR, config_sha256 VARCHAR, ledger_runs
  BIGINT, ledger_events BIGINT, versions BIGINT, deleted BIGINT, seconds
  DOUBLE)`: one row per recorded build; `build_id` counts from 1;
  `causes` is the causes joined by `,`; `ledger_runs` and
  `ledger_events` are the row counts of the current tables
  `extraction_run` and `audit_event` (0 for a missing table), one row per
  ledger run and audit event.
- `schema_log(build_id BIGINT, table_name VARCHAR, column_name VARCHAR,
  change VARCHAR, old_value VARCHAR, new_value VARCHAR)`: `change` is
  `added` (`old_value` null, `new_value` the type), `widened` (old and
  new type), `key_changed` (`column_name` null, the old and new key
  columns as JSON arrays) or `table_removed` (`column_name`, values null).
- `erase_log(erased_at TIMESTAMPTZ, factpull VARCHAR, tables BIGINT,
  keys BIGINT, versions BIGINT)`: one row per erase, counts only: never
  a key, a name or a value, written by `history-eraser`. `record`
  creates it when missing.
- `gap_log(after_build_id BIGINT, before_build_id BIGINT, reason
  VARCHAR)`: builds made between two recorded builds that recorded
  nothing.
- `table_state(table_name VARCHAR PRIMARY KEY, fingerprint VARCHAR,
  key_columns VARCHAR, removed BOOLEAN)` and `row_state(table_name
  VARCHAR, row_key VARCHAR, row_hash VARCHAR, PRIMARY KEY (table_name,
  row_key))`: the last recorded state of each tracked table and of each
  key whose last version is not a tombstone.

One *history table* per tracked table, with its name: `row_key VARCHAR`,
`build_id BIGINT`, `recorded_from TIMESTAMPTZ`, `valid_from TIMESTAMPTZ`,
`valid_to TIMESTAMPTZ`, `cause VARCHAR`, `deleted BOOLEAN`, `row_hash
VARCHAR`, then its *stored columns*, with `PRIMARY KEY (row_key,
build_id)`. In DuckDB the columns get comments: `valid_from` "When a
source first stated this value; null when no source gave a time. Not
when it held in the world.", `valid_to` "When a source first stated a
different value of the same claim; null if none.", `recorded_from`
"When Factpull recorded this version.". Each history table has a view
`<table>_periods`: every column of the table and `recorded_to`, the
`recorded_from` of the next version of the same `row_key` (by
`build_id`), null for the last. In DuckDB it also has two table macros:
`<table>_as_of(ts)`, the rows of `<table>_periods` with `recorded_from
<= ts`, `recorded_to` null or `> ts`, and `deleted` false, without
`deleted` and `row_hash`; and `<table>_changes(t0, t1)`, the rows of the
table with `recorded_from > t0` and `<= t1`, without `row_hash`. Views
and macros name the history table without a database name, so they work
under any name the file is attached as (the macros when the history is
the default database).

## Tracked tables, keys and stored columns

The *model* is `yaml.safe_load` of `model_path` (a dmt-writer
`models/factpull.yml`): its `entities`, each with `name`, `columns`
(each with `name`, `type`, `description`), `primary_key` and
`foreign_keys` (each with `columns`, `references` `ref('<name>')` and
`referenced_columns`). The *tracked tables* are its entities whose name
is not in `UNTRACKED` and does not start with `dmt_`. A table that
`table_state` holds with `removed` false and that is not tracked now is
a *removed table*.

The *row key* of each current row of a tracked table:

1. `claim`: `claim_id`. `claim_value`: the `claim_id` of the `claim` row
   with its `claim_key`, `|`, and its `value`.
2. `entity`: `entity_type`, `|`, and `lower(name)`.
3. A table whose `primary_key` is exactly `["entity_key"]` (a per-type
   table): the row key of the `entity` row with its `entity_key`.
4. A table whose `primary_key` is one column whose `description` is
   `SURROGATE_DESCRIPTION`: the lowercase hex MD5 of its other columns'
   text (below) joined by `|`, then `#<n>`, `<n>` counting from 1 among
   current rows with the same hash, in the order of that column.
5. Otherwise its `primary_key`: the one column's value as text, or for
   several the JSON array of their values as text
   (`json.dumps(list, ensure_ascii=False)` form: `["a", "1"]`).

A null in a key part is the text `\N`. When a row key repeats among a
table's current rows, each of those rows' keys gets `|` and the JSON
array of its own primary key values appended. A column's *text* is
`CAST(<column> AS VARCHAR)` (PostgreSQL `::text`), or `\N` for null.

The *stored columns* are the table's current columns in order, without:
for rule 4 the key column; for rules 2 and 3 `entity_key`; for `claim`
and `claim_value` the `VOLATILE` columns. The *row hash* is the
lowercase hex MD5 of the stored columns' text joined by `|`. The
*fingerprint* of a table is its row count, `:`, and an aggregate of its
rows' hashes that is the same for the same rows in any order (DuckDB:
`bit_xor(hash(<row>))`; PostgreSQL: `sum(hashtextextended(<row>::text,
0))`), as text.

## Valid time

Only `claim` and `claim_value` versions have valid times; every other
version has both null. The *stated time* of an observation (current
table `observation`) is, through its `message_id`, the `message`'s
`sent_at`, else the `conversation`'s `started_at` plus the message's
`start_seconds` seconds, else null. A `claim_value` row's observations
are those with its `claim_key` and, for an `attribute` claim, `value`
equal to its `value`; otherwise `lower` of `entity_name` with each run of
whitespace made one space and trimmed equal to the same of its `value`.
Its `valid_from` is their earliest stated time; its `valid_to` is the
smallest `valid_from` among the same claim's other values that is
greater than its own, else null (null too when its own `valid_from` is
null). A `claim`'s `valid_from` is the
smallest `valid_from` of its values, `valid_to` null. Without those
current tables, both are null.

## Causes

The build's *causes*, in this order, each when it holds:

- `initial`: `build_log` is empty (then it is the only cause);
- `source`: `table_sources_changed` or `other_sources_changed`;
- `model`: `ledger_runs` is greater than the last build's and
  `other_sources_changed` is false;
- `correction`: `ledger_events` is greater than the last build's;
- `config`: `config_sha256` differs from the last build's;
- `upgrade`: `factpull` differs from the last build's;
- `rebuild`: when none of the above holds.

A version's `cause` is the first build cause its table can have: every
table can have `initial`, `config`, `upgrade` and `rebuild`; a table of
`table_entities` can have `source` only when `table_sources_changed`;
`claim`, `claim_value` and `discrepancy` can have every cause; every
other table every cause but `correction`. With none, `rebuild`.

## check

`check` reads the history without changing it and returns
`{"format": <int>, "builds": <build_log row count>}`, or `None` when
there is no history (no file for `duckdb`; no `factpull_history` schema
for `postgres`). It raises `HistoryError`:

- when the file cannot be opened read-only, or the schema not read, or
  `history_meta` or `build_log` is missing, or `history_meta` has no
  `format` row whose value is a decimal integer: `cannot read the
  history <location>: <reason>; restore it from a backup, move it away
  to start a new history, or set history = false under [output]`, where
  `<reason>` is the error's first line or `no history_meta table` / `no
  build_log table` / `no format in history_meta`;
- when the format is greater than `FORMAT`: `the history <location> has
  format <n>, newer than this Factpull reads (1); upgrade Factpull, or
  set history = false under [output]`.

## record

`record` appends one build to the history, as one transaction:

1. Run `check`. With no history, create it: for `duckdb`, everything
   below is written into `<path>.tmp` (removed first, with its `.wal`,
   when present), which is closed after the commit and moved to `<path>`
   with `os.replace`; for `postgres`, the schema is created inside the
   transaction. Create the bookkeeping tables and the `history_meta` rows.
2. Begin the transaction. The new `build_id` is the largest one plus 1.
3. For each tracked table, in model order, then each removed table, in
   name order: compute its fingerprint and key columns. A tracked table
   whose fingerprint and key columns equal its `table_state` row is
   skipped. Otherwise:
   - When its key columns differ from those of its `table_state` row,
     add a `key_changed` row to `schema_log`.
   - Create its history table when missing (with a `schema_log` `added`
     row per stored column), else widen it: add each stored column it
     lacks (`added`), and, when the *wider type* of a history column's
     type and the current column's type is not the history column's
     type, change the column to it (`widened`). The wider type is: `BIGINT` for two of `SMALLINT`,
     `INTEGER`, `BIGINT`; `DOUBLE` for an integer type and `DOUBLE`;
     `TIMESTAMP`/`TIMESTAMPTZ` for `DATE` and that type; else `VARCHAR`
     (`text`). A history column the table no longer has stays and is
     null in new versions. Views and macros are created or replaced
     after any change of columns.
   - Insert a version for each current row whose row key has no
     `row_state` row or one with another hash (`deleted` false), and a
     tombstone (`deleted` true, stored columns null) for each `row_state`
     key of the table that no current row has; then make `row_state`
     match the current rows. A removed table gets a tombstone for each of
     its `row_state` keys, a `table_removed` row in `schema_log`, and
     `removed` true.
   - Set its `table_state` row; then call `on_table(<table name>)` when
     `on_table` is given.
4. Insert the `build_log` row (`recorded_at` is `build.built_at`). When
   `previous_history` is `False` and there was an earlier build, insert
   a `gap_log` row (`after_build_id` the earlier build, `before_build_id`
   this one, `reason` `history was off`).
5. Run the checks on every table written in step 3; then commit.

Each version's `build_id`, `recorded_from` (`build.built_at`) and
`cause` are this build's. When the current DuckDB file does not exist,
`record` raises `HistoryError` (`no database at <path>`) before step 1.

**Checks.** For each table written: (a) no `row_key` has two versions
with this `build_id`; (b) each `row_state` key's latest version (largest
`build_id`) is not a tombstone and has its `row_hash`, and each key
whose latest version is not a tombstone has a `row_state` row; (c) for
each foreign key of the model whose table and referenced table are both
tracked and whose referenced columns are the referenced table's own
key (rule 5), each new version's non-null referencing value (as a row
key) has a `row_state` row in the referenced table. The first failure,
checks in that order and keys in sort order, rolls the transaction back
and raises `HistoryCheckError` with `check` `a`, `b` or `c`, the table,
the key, and the message `history check failed: <table> key <key>:
<what>; the history was not changed`, `<what>` one of `recorded twice in
one build`, `open versions do not match the last state`, `refers to
<referenced table> <value>, which has no current version`.

On any other error the transaction is rolled back, a `.tmp` file is
removed, and the error is raised as `HistoryError` with its first line.

## parse_as_of

`tz` defaults to the local time zone (`datetime.now().astimezone()`'s).
`YYYY-MM-DD` means the last microsecond of that day in `tz`
(`23:59:59.999999`). `datetime.fromisoformat` text with a time is taken
as is when it has an offset, else in `tz`. Anything else raises
`HistoryError("bad --as-of value <text>: use a date (2026-12-20) or a
date and time (2026-12-20T15:00, with an optional offset)")`.

## open_as_of

Runs `check`; with no history it raises `HistoryError("no history at
<location>; builds keep one when history is true under [output]")`. When
`at` is before the first build's `recorded_at`, it raises
`HistoryError("history starts at <recorded_at ISO 8601>; nothing was
recorded before it")`. Otherwise it returns an `AsOf` whose connection
shows, under each history table's name (a removed table shows no rows
after its removal), the rows recorded as of `at`: each
key's last version with `recorded_from <= at`, when that is not a
tombstone, with columns `row_key`, `recorded_from`, `valid_from`,
`valid_to`, then the stored columns, and no other table: for `duckdb`
a new in-memory DuckDB connection with the history attached read-only as
`history` and one temporary view per table, each reading
`history.main.<table>`; for `postgres` a psycopg connection whose
`search_path` is `pg_temp`, with one temporary view per table reading
`factpull_history.<table>`. `warnings` holds, for each `gap_log` row
whose `after_build_id`'s `recorded_at` is `<= at` and whose
`before_build_id`'s is `> at`, `history was off between <after ISO> and
<before ISO>; changes made then were recorded at <before ISO>`.

