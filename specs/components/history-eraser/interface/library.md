# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `history_eraser.py`.

```
match_name(name: str, text: str | None) -> bool
erase(target: str, duckdb_path: str, postgres_url: str, *, name: str | None = None, keys: dict | None = None,
      claim_ids: set | None = None, entity_keys: set | None = None, apply: bool = False,
      factpull: str = "unknown", repo_root: str = ".") -> EraseResult
class EraseResult
```

It works on the history store that `history-store`'s interface
describes (its location, tables, `row_state`, `table_state`, `erase_log`
and the checks (a) and (b) of `record`), reached through dependency
loading for `history_path`, `check`, `HistoryError` and
`HistoryCheckError`.

`EraseResult` is a dataclass (`eq=True`), built by keyword:
`EraseResult(location: str, keys: dict[str, list[str]], versions:
  int, applied: bool)`: the history table names with the keys erased (or,
  without `apply`, that would be), each list sorted, tables without keys
  left out; the number of versions of those keys; whether it erased.

## match_name

`match_name(name, text)` is true when `text` is not `None`, `name`
stripped is not empty, and the stripped name occurs in `text` as a whole
word, comparing both after `unicodedata.normalize("NFC", ...)` and
`str.casefold()`: the character before the occurrence, if any, and the
one after it, if any, are not word characters (`re` `\w`). So
`match_name("zoe", "Zoe's notes")` and `match_name("ZOË", "zoe\u0308")`
are true, `match_name("ada", "Adams")` false.

## erase

`erase` removes every version of chosen keys from the history, for
`factpull erase`. A key is chosen when: it is in `keys[<table>]`; its
table is `claim` and it is in `claim_ids`, or its table is `claim_value`
and it starts with `<an id of claim_ids>|`; it is in `entity_keys` and
its table is `entity` or a table whose `table_state` `key_columns` is
`["entity_key"]`; or `name` is given and `match_name(name, v)` is true
for `v` the key or the value of any `VARCHAR` (`text`) column of any of
its versions. With no history (`check` returns `None`) it returns an
empty result. A `check` error is raised.

Without `apply`, it only reads, and returns what it would erase. With
`apply`, when anything is chosen:

- `duckdb`: it writes a new file `<path>.tmp` (removed first, with its
  `.wal`, when present) holding every table, view and macro of the
  history with the chosen keys' versions and `row_state` rows left out,
  `table_state`'s `fingerprint` set to the empty text for each table
  that lost a key, and an `erase_log` row added (`erased_at` the current
  time, the counts of tables, keys and versions). It runs the checks (a)
  and (b) of `record` on every table of the new file, closes it, and
  moves it over the history file with `os.replace`; then removes any
  `<path>.wal` and `<path>.tmp.wal`. The old file is untouched until the
  move, and no erased value remains in the new file's bytes, since it is
  written afresh.
- `postgres`: it deletes those rows and adds the `erase_log` row in one
  transaction, runs the checks, commits, and then runs `VACUUM FULL` on
  each table it changed, so their old row versions are rewritten away.
  When `VACUUM FULL` fails, it raises `HistoryError("erased, but old row
  versions stay in the database files until VACUUM FULL runs:
  <error>")`. Server backups and WAL archives are beyond its reach.

A failed check removes the `.tmp` file (DuckDB) or rolls back
(PostgreSQL) and raises `HistoryCheckError` as `history-store` `record` does; the
history is then unchanged. A later `history-store` `record` writes a new version of an
erased key that is still a current row, since its `row_state` is gone
and its table's fingerprint no longer matches.
