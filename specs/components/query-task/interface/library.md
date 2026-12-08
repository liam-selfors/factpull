# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `query_task.py`.

```
main(argv: list[str], *, repo_root: str = ".") -> int
format_value(value: object) -> str
```

`argv` is `["query", SQL]` optionally followed by `--workspace DIR`, and
optionally `--no-header`.

## Behavior

The workspace is `fp-config` `find_workspace(DIR or the current
directory)`; the config is `load_config(workspace)`. When
`output.target` is not `duckdb`, print `factpull: query supports only the
duckdb target` to stderr and return 3. When `output.duckdb_path` does not
exist, print `factpull: no database at <path>; run factpull build first`
to stderr and return 1. Otherwise open it read-only with `duckdb`, run
the SQL, and print the column names joined by a tab (unless
`--no-header`), then each row's values through `format_value` joined by a
tab, each line ending in `\n`. Return 0. A database error prints
`factpull: <message>` to stderr and returns 1; a configuration error or
bad arguments return 3 with `factpull: <message>` on stderr.

## Values

`format_value`: `None` is the empty string; `True`/`False` are `true` and
`false`; a `float` with no fractional part prints without `.0`; a
`decimal.Decimal` prints with `str`; a `date` or `datetime` prints with
`isoformat()`; anything else with `str`. Each tab or newline inside a
value is replaced by one space.
