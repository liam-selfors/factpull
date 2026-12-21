# Library

One module file, `table_profiler.py`.

```
normalize_name(text: str, position: int) -> str
shorten_name(name: str) -> str
infer_type(values: list[str | None]) -> str
profile_table(name: str, source_id: str, columns: list[str], rows: list[list[str | None]]) -> TableProfile
find_relationships(profiles: list[TableProfile], rows_by_table: dict[str, list[list[str | None]]]) -> list[Inclusion]
```

`TableProfile`, `ColumnProfile` and `Inclusion` are dataclasses
(`eq=True`) with the fields of their data documents, built by keyword.
`TableProfile` also has a last field `full_name: str`, declared
`field(default="", compare=False)`: the table name normalized without
`normalize_name`'s final `shorten_name` step. `""` means the same as
`name`. A table's *full name* F is `full_name`, or `name` when that is
`""`.

## Names

`normalize_name(text, position)`: apply Unicode NFKD and drop non-ASCII
characters; insert `_` between a lowercase letter or digit and a
following uppercase letter (`OrderID` becomes `Order_ID`); lowercase;
replace each run of characters other than `a`–`z` and `0`–`9` with one
`_`; strip leading and trailing `_`; prefix `c_` if the result starts with
a digit; if the result is empty, return `column_<position>` (position is
1-based); finally apply `shorten_name`.

`shorten_name(name)`: a name of at most 63 characters (PostgreSQL's
identifier limit) is returned unchanged; a longer one becomes its first
54 characters, `_`, and the first 8 lowercase hex characters of the
SHA-256 of the whole name. Every name Factpull derives by adding a
suffix (`_2`, `_key`, `_id`, …) to a normalized name passes through
`shorten_name` again after the suffix is added. Table names use the same function with position 1, then
`table` instead of `column_1` when empty.

## Types

`infer_type(values)` looks only at non-`None` values (each already
stripped) and returns the first rule that every one of them satisfies:

1. No values at all: `string(16)`.
2. Each, lowercased, is one of `true`, `false`, `yes`, `no`: `boolean`.
3. Each matches `^[+-]?[0-9]+$`: `integer` if every value is within
   −2,147,483,648 … 2,147,483,647, else `bigint` if within the signed
   64-bit range, else `decimal(38,0)`.
4. Each matches `^[+-]?([0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)$`: `decimal(p,s)`,
   where `s` is the most digits any value has after its `.` and `p` is the
   most digits any value has before its `.` (at least 1) plus `s`; when
   `p` would exceed 38, `float64` instead.
5. Each is a valid calendar date `YYYY-MM-DD`: `date`.
6. Each matches `YYYY-MM-DD` then `T` or a space then `HH:MM` with
   optional `:SS` and optional fraction, and is a valid date-time (a valid calendar date, hour 00–23, minute
   00–59, second 00–59; the fraction is `.` and one or more digits; an
   offset's hour 00–23 and minute 00–59; `24:00` is not valid):
   `timestamp_tz` when every value ends in `Z` or a `±HH:MM` offset,
   `timestamp` when none does; when some do and some do not, rule 7.
7. Otherwise `string(n)`, `n` the smallest of 16, 64, 256, 1024, 4096 at
   least the longest value's length in characters; `string` when longer.

## Profiles and keys

`profile_table` normalizes the table name (setting `name` to the
result and `full_name` to the result before its final `shorten_name`
step) and each column name (by position), then de-duplicates column names by appending `_2`, `_3`, … to
later repeats, each result passed through `shorten_name` (and the
next number tried if that collides). Each column's `source_name` is its header text exactly as given in
`columns`, before normalization and de-duplication. For each column it
records the inferred type, whether any
value is `None`, the null count, the distinct non-null count and the
longest value's length (0 when none). A column is a *key candidate* when
it has no `None`, at least one row, and no repeated value, and its type
is `integer`, `bigint` or `string(n)`.

The primary key is the first of these that exists: a key candidate named
`id`; a key candidate named `shorten_name(F + "_id")`, or
`shorten_name(<F without a trailing s> + "_id")`, F the table's full
name;
the first key candidate in column order whose name ends in `_id` or is
`code` or `key`. Otherwise it is `[]` (schema inference adds a surrogate
key).

## Relationships

`find_relationships` uses `rows_by_table`, keyed by normalized table
name, with each row's cells in the profile's column order. For each
column C of each table T that is not T's primary key column, and each
other table P whose primary key is one column K:

- C's non-null distinct values are a non-empty subset of K's values,
  compared as text, and
- C's type and K's type are both in {`integer`, `bigint`} or both
  `string(n)`.

Of the P that pass for one C, the *name matches* are those for which
`shorten_name(F + "_id")` or `shorten_name(<F without a trailing s> +
"_id")` equals C's name, F being P's full name. When there is exactly
one name match, keep it. When there are several, keep the one whose
`source_id` equals that of C's table if exactly one does, else keep
none. When there is no name match, set aside every P whose key is a row
count, then keep the P if exactly one is left, else keep none. A key is a *row count* when its
values, read as integers, are exactly 1 to the table's `row_count`
(generated ids and row numbers look like this, and any small-number
column such as a quantity would match them by value alone). (The source only breaks ties between name matches; a
table in C's own file never wins over a name match from another file.) Results are sorted by
(`from_table`, `from_column`).
