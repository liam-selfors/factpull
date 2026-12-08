# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `build_task.py`.

```
main(argv: list[str], *, repo_root: str = ".") -> int
DMT_ENV = "FACTPULL_DMT"
```

`argv` is `["build"]` optionally followed by `--workspace DIR`. Every
dependency is reached through dependency loading with `repo_root`. The
`dmt` command run is `os.environ["FACTPULL_DMT"]` when set, else `dmt`.

## Steps

1. Workspace: `fp-config` `find_workspace(DIR or the current directory)`,
   then `load_config`.
2. Sources: `source-discovery` `discover(config.sources.paths,
   config.sources.exclude, workspace)`. Sources of kind other than `table`
   are skipped.
3. Tables: `tabular-reader` `read_table(path)` for `.csv` and `.tsv`; for
   `.xlsx`, `read_table(path, sheet)` for each name of `list_sheets(path)`.
4. Profiles: `table-profiler` `profile_table(table.name, source.source_id,
   table.columns, table.rows)` per table, in source-id order then sheet
   order. When a profile's name repeats an earlier one, `_2`, `_3`, … is
   appended to it. Then `find_relationships(profiles, rows_by_table)` with
   each table's rows under its profile's name.
5. Model: `table-modeler` `build_model(profiles, inclusions)`.
6. Project: `dmt-writer` `write_project(model, config.output.project_dir,
   config.output.target, config.output.duckdb_path,
   config.output.postgres_url)`.
7. Deploy: `dmt-runner` `run_dmt(project_dir, [cmd])` for `compile`,
   `plan`, `apply`, in that order, with `env`
   `{"FACTPULL_PG_PASSWORD": <password from postgres_url, or "">}`.
8. Load: `record-loader` `load(target, duckdb_path, postgres_url, schema,
   batches)` with `schema` `main` for `duckdb` and `public` for
   `postgres`, and one `RowBatch` per entity, described below.
9. Test: `run_dmt(project_dir, ["test"])`.
10. State: `source-discovery` `save_state(sources, <workspace>/.factpull/state.json)`
    with every discovered source.

## Rows and provenance

An entity's `RowBatch` has the entity's field names as `columns`, their
types as `types`, and one row per table row: the table's cells in column
order, preceded by the 1-based row number as text when the model gave the
entity a surrogate key. For each non-`None` cell of a table column there
is one `ProvenanceRow`: `entity` the entity name; `entity_key` the row's
primary key values joined by `|`; `field` the field name; `source_id` the
table's source id; `location` `row <n>, column <source_name>` (`n`
1-based), with ` of sheet <sheet>` appended for Excel; `quote` the cell
text; `confidence` `1.0`.

## Output

stdout, one line each, in this order:

- `Read <t> table(s) from <s> source(s); skipped <k> source(s) of other kinds`
- `Model: <e> entities, <r> relationships -> <project_dir>`
- `Loaded <n> rows into <entity>` per entity, in model order
- dmt's test output, as dmt printed it
- `Build complete` when the dmt test result is `ok`, else `Build finished with failing tests`.

## Exit codes and errors

0 when every step succeeds and dmt's tests pass. 1 when a dmt command is
not `ok`, a load fails, or dmt's tests fail: print `factpull: dmt <cmd>
failed (exit <code>)` and each of its diagnostics as `  <path>:<line>:
<severity> <code>: <message>` to stderr (for a load failure,
`factpull: load failed: <message>`), and stop. 3 for a configuration,
discovery or table-reading error, `dmt` not found, or a bad argument:
print `factpull: <message>` to stderr. When no table source exists,
print `factpull: no table sources found` to stderr and return 1.

## Test fixtures

Tests make a workspace with a `factpull.toml` whose `[output]` sets
`duckdb_path` inside `tmp_path`, and a fake `dmt`: an executable script in
`tmp_path`, named by `FACTPULL_DMT`, that appends its first argument to a
log file and exits 0, printing `Tests: 1 passed, 0 failed, 0 errored` for
`test`, unless a criterion says otherwise. A fake `dmt` creates no table,
so such tests create the expected tables in the DuckDB file themselves
before calling `main`.
