# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `query_task.py`.

```
main(argv: list[str], *, repo_root: str = ".") -> int
format_value(value: object) -> str
```

`argv` is `["query", SQL]` optionally followed, in any order, by
`--workspace DIR`, `--no-header` and `--as-of WHEN`. Arguments are checked before
anything else: a missing SQL, an SQL starting with `-`, an option missing
its value, an unknown option or an extra argument prints exactly
`factpull: usage: factpull query SQL [--workspace DIR] [--no-header] [--as-of WHEN]\n`
to stderr, prints nothing to stdout, and returns 3 without reading any
file.

## Behavior

The workspace is `fp-config` `find_workspace(DIR or the current
directory)`; the config is `load_config(workspace)`. When
`output.target` is not `duckdb`, print `factpull: query supports only the
duckdb target` to stderr and return 3. When `output.duckdb_path` does not
exist, print `factpull: no database at <path>; run factpull build first`
to stderr and return 1. Otherwise open it read-only with `duckdb`; when
`history-store` `history_path(<duckdb_path>)` exists, attach it read-only
as `history` (`ATTACH '<path>' AS history (READ_ONLY)`, the path's `'`
doubled), so queries can read `history.<table>_periods`; when that
fails, print `factpull: history not attached: <message>` to stderr (one
line, as below) and go on without it. Run the SQL, and print the column names joined by a tab (unless
`--no-header`), then each row's values through `format_value` joined by a
tab, each line ending in `\n`. Return 0. A database error prints
exactly `factpull: <message>\n` to stderr, where `<message>` is `str()` of
the error with each run of whitespace that contains a newline (`\r` or
`\n`) replaced by one space and leading and trailing whitespace
stripped, so the output is always exactly one line; it prints nothing to
stdout and returns 1. A configuration error is printed the same way and
returns 3.

## As of a moment

With `--as-of WHEN`, after the workspace and config: `history-store`
`parse_as_of(WHEN)`; a `HistoryError` prints `factpull: <message>` to
stderr and returns 3. Then `open_as_of("duckdb", <duckdb_path>, "",
<at>)` replaces opening the database (the database need not exist); a
`HistoryError` prints `factpull: <message>` to stderr and returns 1.
Otherwise print `factpull: as of <at.isoformat()>` to stderr, then
`factpull: warning: <w>` for each of its `warnings`, run the SQL on its
`connection`, and print the result as above. So the query sees only the
tracked tables, as they were then.

## Values

`format_value`: `None` is the empty string; `True`/`False` are `true` and
`false`; a `float` with no fractional part prints without `.0`; a
`decimal.Decimal` prints with `str`; a `date` or `datetime` prints with
`isoformat()`; anything else with `str`. Each tab or newline inside a
value is replaced by one space.

## Dependency loading

Each dependency is loaded by file path every time a function needs it,
never by a bare `import` and never cached outside `sys.modules`. The
file is `<repo_root>/gen/<slug>/<module>.py` when `<repo_root>/gen/<slug>/`
exists, otherwise the same path under the tool root: the parent of the
`gen` directory that holds this component's own module file. When
`sys.modules[<module>]` already holds a module whose `__file__` resolves
to that same file, it is used as is; otherwise the file is executed and
the new module is stored as `sys.modules[<module>]`.
