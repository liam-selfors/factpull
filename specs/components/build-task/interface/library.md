# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `build_task.py`.

```
main(argv: list[str], *, repo_root: str = ".") -> int
DMT_ENV = "FACTPULL_DMT"
```

`argv` is `["build"]` optionally followed by `--workspace DIR`,
`--force` and `--replace`, in any order. Every
dependency is reached through dependency loading with `repo_root`. The
`dmt` command run is `os.environ["FACTPULL_DMT"]` when set, else `dmt`.

## Steps

1. Workspace: `fp-config` `find_workspace(DIR or the current directory)`,
   then `load_config`.
2. Sources: `source-discovery` `discover(config.sources.paths,
   config.sources.exclude, workspace)`. Table sources are those of kind
   `table`; conversation sources are those for which
   `conversation-pipeline` `is_conversation_source` is true; tree sources
   are the other sources of kind `tree` whose file name's last extension,
   compared case-insensitively, is `.json`, `.jsonl`, `.ndjson` or
   `.xml`; log sources are those of kind `log`; every other source is
   skipped. Steps 3 to 5 run only when there is a table, tree or log
   source.
2a. Up to date: unless `--force` was given, the build stops here, prints
   `Nothing changed since the last build` to stdout and returns 0, when
   all of these hold: `<workspace>/.factpull/state.json` and
   `<workspace>/.factpull/build.json` exist; `source-discovery`
   `compare(sources, <state.json>)` has empty `new`, `changed` and
   `removed`; `build.json`'s `config_sha256` equals the lowercase hex
   SHA-256 of `<workspace>/factpull.toml`'s bytes; its `ledger_sha256`
   equals the current *ledger hash*; its `factpull` equals the current
   *factpull version*; and, when `config.output.target` is
   `duckdb`, the file `config.output.duckdb_path` exists. The factpull
   version is `importlib.metadata.version("factpull")`, or `unknown`
   when that raises `PackageNotFoundError`. The ledger hash is the
   lowercase hex SHA-256 of, for each regular file under
   `<workspace>/.factpull/ledger` in order of its path relative to that
   folder (with `/` separators), the UTF-8 bytes of `<relative path>\n`
   followed by the lowercase hex SHA-256 of the file's bytes and `\n`;
   with no such file it is the SHA-256 of no bytes. So a decision that
   `factpull resolve` appends makes the next build run in full. A
   `build.json` that is not a JSON object with those three string keys
   counts as missing.
2b. Own database (D7), for `duckdb`, when the file
   `config.output.duckdb_path` exists: open it read-only with the
   `duckdb` module and list its *other objects*, the objects Factpull
   did not create. Factpull's objects are the schema `main`; the table
   `main.factpull_provenance`; dmt's own tables, `main` tables whose name
   starts with `dmt_`; and the table `<schema>.<name>` of each entry of
   `entities` in `<config.output.project_dir>/models/factpull.yml` (read
   with `yaml.safe_load`; a missing or unreadable file, or one without
   such a list, names none), the model of the last build, which the
   project describes. Every other table, view, sequence, macro, index,
   type or schema of the file (`duckdb_tables()`, `duckdb_views()`,
   `duckdb_sequences()`, `duckdb_functions()` of type `macro` or
   `table_macro`, `duckdb_indexes()`, `duckdb_types()` and
   `duckdb_schemas()`, each without internal entries and limited to that
   file's database) is an other object, written `<schema>.<name>
   (<kind>)`, or `<schema> (schema)` for a schema, `<kind>` one of
   `table`, `view`, `sequence`, `macro`, `index`, `type`. When there is
   any and `--replace` was not given, print to stderr
   `factpull: <duckdb_path> holds objects Factpull did not create:
   <objects>` (sorted, joined by `, `), then `factpull: keep your own
   tables and views in a separate database file that attaches this one
   read-only, ATTACH '<duckdb_path>' AS factpull (READ_ONLY), or run
   factpull build --replace to drop them`, and return 3, before any
   other step, so nothing is changed: no ledger, project, database or
   state file. With `--replace`, print `Replacing <n> object(s) Factpull
   did not create: <objects>` to stdout and go on; the swap in step 9a
   replaces the file, so they are gone after it, and a build that fails
   before step 9 leaves them as they were. PostgreSQL is not checked:
   a table a person adds to its schema stays outside dmt's model, as D4
   states.
3. Tables: for a table source, `tabular-reader` `read_table(path)` for
   `.csv` and `.tsv`; for `.xlsx`, `read_table(path, sheet)` for each
   name of `list_sheets(path)`. For a tree source, `tree-flattener`
   `flatten(tree-reader read_tree(path), <file name without its last
   extension>)`; each `FlatTable` is a table with its `name`, `columns`
   and `rows`, and its `pointers` give its provenance locations. For a
   log source, `tree-flattener` `flatten(log-reader read_log(path).records,
   <file name without its last extension>)`, the same way. Sources
   are read in source-id order, a source's tables in the order its
   reader returns them; this is the *table order*.
4. Profiles: `table-profiler` `profile_table(table.name, source.source_id,
   table.columns, table.rows)` per table, in table order. When a profile's name repeats an earlier one, `_2`, `_3`, … is
   appended to it and the result passed through `table-profiler`
   `shorten_name`. Then `find_relationships(profiles, rows_by_table)` with
   each table's rows under its profile's name.
5. Model: `table-modeler` `build_model(profiles, inclusions)`.
5a. Conversations, only when there is a conversation source:
   `conversation-pipeline` `build_conversations(conversation sources,
   model=None when config.model.provider is "none", else
   config.model.extract_model, cache_dir=<workspace>/.factpull/llm,
   max_chars=config.extract.chunk_chars,
   min_confidence=config.extract.min_confidence, reserved=<the table
   model's entity names>, passes=config.extract.passes,
   ledger_dir=<workspace>/.factpull/ledger, now=<the current UTC time
   as YYYY-MM-DDTHH:MM:SSZ>, tables=<one dict {"source_id", "entity",
   "columns", "rows"} per table read in step 3, in step 4's order, with
   "entity" its profile's name>)`. The ledger keeps every pass's
   observations across builds, so discrepancies are tracked over time. The model used from here on has the table
   model's entity types and relationships followed by the conversation
   model's; with no table source, only the conversation model's.
5b. Parties, only when there is no conversation source and step 3 read
   at least one table: `party-resolver` `resolve_parties([], [],
   <the tables argument step 5a states>, model=None when
   config.model.provider is "none", else config.model.extract_model,
   cache_dir=<workspace>/.factpull/llm, reserved=<the table model's
   entity names>)`. When it finds at least one party (`parties` not
   empty), its model's entity types and relationships follow the table
   model's, and its batches follow the table batches; with none, nothing
   is added, so a workspace whose tables name no person or organization
   gets no empty `party` tables. So
   the same company or person named in two tables is joined whether or
   not there is a conversation source; with a conversation source,
   `ledger-pipeline` resolves parties instead.
6. Project: `dmt-writer` `write_project(model, config.output.project_dir,
   config.output.target, <db path>, config.output.postgres_url)`. For
   `duckdb`, `<db path>` is the *next database*,
   `<config.output.duckdb_path>.next`, removed first (with any
   `<next>.wal`) when it exists: the build deploys and loads into a new
   file, so a source whose shape changed (a new column without blanks, a
   column that lost its last blank, a table that now needs a generated
   key) never meets the previous build's rows, and the previous database
   stays as it was until the swap in step 9a. For `postgres`, `<db path>`
   is `config.output.duckdb_path` (unused).
7. Deploy: `dmt-runner` `run_dmt(project_dir, args)` with `args`
   `["compile"]`, `["plan"]` and `["apply", "--allow-destructive"]`
   (D4: every table is reloaded on each build, so a destructive plan
   loses nothing), in that order, with `env`
   `{"FACTPULL_PG_PASSWORD": <password from postgres_url, or "">}`.
7r. Replan, `postgres` only. When `plan` exits 2 and
   `<project_dir>/target/plan.json` has a non-empty `refusals` list, each
   item with `code` `E501` and `relation_key` `public.<table>` naming a
   model entity: remove `.factpull/build.json` if it exists, call
   `empty_tables(postgres_url, "public", changed, tables)` (`changed` the
   refused tables, unique, in order; `tables` the entity names), print
   its names, if any, as the 7r `Emptied` line (the tables are then
   *emptied*; `LoadError` is a load failure), and run `plan` once more,
   going on with that result. Any other failed `plan` fails the build
   with nothing emptied.
7a. Make room, for `postgres` only, after `plan` and before `apply`.
   PostgreSQL refuses a new required column, or text that becomes a
   number, while the previous build's rows are there. D4 allows emptying
   them, since every row is rebuilt from the sources, but a build does it
   only when the plan needs it. The plan is the JSON object in
   `<project_dir>/target/plan.json`, with a list `steps` whose items have
   a `kind`, a `relation_key` (`<schema>.<table>` or null) and `reasons`,
   a list whose items have a `detail` object; when the file is missing or
   is not such an object, no step needs it. A step *needs room* when its
   `kind` is
   - `add_column`, and a reason's detail has `requires_empty_table` true;
   - `alter_column_type`, unless every reason's detail has `change`
     `widening`;
   - `alter_column_nullable`, and a reason's detail has `nullable` false;
   - `add_constraint` or `rebuild_table`.

   When a step needs room, remove `<workspace>/.factpull/build.json` if it
   exists (so that no later build takes emptied tables for up to date),
   then call `record-loader` `empty_tables(postgres_url, "public",
   changed, tables)`: `changed` the table names of the steps that need
   room, without repeats, in plan order; `tables` the model's entity
   names, then the table names of the plan's `drop_table` steps. When it
   returns names, print the `Emptied` line (see "Output"); from then on
   the build has *emptied* the tables. A `LoadError` ends the build as a
   load failure, with nothing emptied and `apply` not run.
   Without a step that needs room, no row is touched outside `load`'s own
   transaction.
8. Load: `record-loader` `load(target, <db path>, postgres_url, schema,
   batches)` with `schema` `main` for `duckdb` and `public` for
   `postgres`, and one `RowBatch` per table entity, described below,
   followed by the conversation pipeline's batches.
9. Test: `run_dmt(project_dir, ["test"])`.
9a. Swap, for `duckdb`, once step 9 has run (whether or not the tests
   pass): `os.replace(<next>, config.output.duckdb_path)`, removing any
   `<duckdb_path>.wal` first and moving `<next>.wal` too when it exists;
   then `write_project` runs again with `config.output.duckdb_path`, so
   the project points at the real file.
   When any step before 9 fails, `<next>` and `<next>.wal` are removed,
   the previous database is untouched, and the project is put back, as
   "Project on failure" states.
10. State: `source-discovery` `save_state(sources, <workspace>/.factpull/state.json)`
    with every discovered source, then write `<workspace>/.factpull/build.json`
    as `json.dumps({"config_sha256": ..., "factpull": ..., "ledger_sha256":
    <the ledger hash, computed after this build's own ledger writes>},
    indent=2,
    sort_keys=True) + "\n"`. Neither is written when an earlier step
    fails, so a failed build is never treated as up to date.

## Project on failure

The project describes the database, so `factpull export` and `factpull
query` never describe tables the database does not have. Before step 6,
the build copies `config.output.project_dir`, when it exists, to a new
temporary folder beside it (`tempfile.mkdtemp(dir=<its parent>)`). To
*put the project back*: delete `project_dir`, then move the copy to
`project_dir` with `os.replace`, or, when there was no project before the
build, leave `project_dir` deleted. The copy is deleted when the build
ends, whether it was used or not.

- `duckdb`: when any step from 6 to 8 fails, the project is put back,
  since the previous database is untouched.
- `postgres`: when step 6 fails, or `compile` or `plan` in step 7 fails,
  the project is put back, since nothing was applied. Once `apply` has
  run, the database may already have the new shape, so the new project
  stays.



An entity's `RowBatch` has the entity's field names as `columns`, their
types as `types`, and one row per table row: the table's cells in column
order, preceded by the 1-based row number as text when the model gave the
entity a surrogate key. For each non-`None` cell of a table column there
is one `ProvenanceRow`, made lazily: the batch's `provenance` is a
generator that yields them in row order, then column order, so the build
never holds one object per cell. Each `ProvenanceRow` has `entity` the entity name; `entity_key` the row's
primary key values joined by `|`; `field` the field name; `source_id` the
table's source id; `location` `line <n>, column <source_name>` for delimited text and
`row <n>, column <source_name> of sheet <sheet>` for Excel, `<n>` the
row's entry in the table's `lines` (the file's own line or worksheet
row, so skipped blank lines do not shift it); `quote` the cell
text; `confidence` `1.0`. For a table from a tree source, `location` is
`pointer <p>`, `<p>` the cell's pointer in the `FlatTable`
(`pointer /data/0/items/1/sku`), or `document root` when that pointer is
the empty string, the whole document (a generated key of a record that
is the document itself). For the first table of a log source,
`location` is instead `line <n>, field <source_name>`, `<n>` the row's
`log_line` cell (`line 12, field message`), and `quote` is the text the
line wrote when log-reader changed the value: row `i`'s entry in the
`LogRead`'s `written` (`written[i]`) under the column's name, when it
has one, else the cell text (`quote` `30/Mar/2001:09:19:58 -0600` for a
`time` cell `2001-03-30T09:19:58-06:00`); its other tables use
`pointer <p>`, likewise.

## Output

stdout, one line each, in this order:

- `Replacing <n> object(s) Factpull did not create: <objects>`, only
  with `--replace` when step 2b found any

- `Read <t> table(s) from <s> source(s); skipped <k> source(s) of other kinds`,
  where `<t>` counts the tables of step 3, `<s>` table, tree and log
  sources, and `<k>` sources that are none of table, tree, log or
  conversation sources
- `Read <c> conversation(s) with <m> message(s) from <n> source(s); <f> fact(s) kept, <r> rejected`,
  only when there is a conversation source, with the pipeline's counts;
  when `<r>` is not 0, followed by ` (<reason> <n>, ...)` from
  `rejected_by_reason`, in its key order, joined by `, `
- `Discrepancies: <o> open, <a> accepted, <r> resolved`, only when
  there is a conversation source, from the pipeline's `ledger`; when
  `<o>` is not 0, ` (<kind> <n>, ...)` from `open_by_kind`, in its key
  order, joined by `, `, follows `<o> open`
- `Model: <e> entities, <r> relationships -> <project_dir>`
- `Emptied <n> table(s) to apply the new model: <name>, <name>`, from step 7r
- `Emptied <n> table(s) whose rows may not fit the new model: <name>, <name>; they stay empty until a build succeeds`,
  only when step 7a emptied tables, with the names it returned
- `Loaded <n> rows into <entity>` per entity, in model order
- dmt's test output, as dmt printed it
- `Build complete` when the dmt test result is `ok`, else `Build finished with failing tests`.

Each line is printed as soon as the step it reports is done (the
`Read` lines after step 5a, before step 6; `Model:` after step 6;
each `Emptied` line after its step (7r or 7a); each
`Loaded` line after step 8), so the lines of completed steps are on
stdout when a later step fails. For each source the pipeline skipped,
`factpull: skipped <source_id>: <message>` goes to stderr after the
`Read` lines, and the build goes on.

## Exit codes and errors

0 when every step succeeds and dmt's tests pass. 1 when a dmt command is
not `ok`, a load fails, or dmt's tests fail: print `factpull: dmt <cmd>
failed (exit <code>)` and each of its diagnostics as `  <path>:<line>:
<severity> <code>: <message>` to stderr, or, when it has no
diagnostic, its last 20 non-empty lines of stderr then stdout, each
indented by two spaces, so dmt's reason is shown (for a load failure,
`factpull: load failed: <message>`), and stop. When step 7r or 7a has emptied
the tables and the second `plan`, `apply` or the load then fails, or `dmt` is not found,
`factpull: the tables are empty until the next successful build` is the
last line on stderr. 3 for a configuration,
discovery, table-reading, tree-reading (`TreeReadError`) or
log-reading (`LogReadError`) error, `dmt` not found, a bad argument, or
other objects in the DuckDB file without `--replace` (step 2b, which
prints its own two lines):
print `factpull: <message>` to stderr. When no table, tree, log or conversation source exists, print
`factpull: no table or conversation sources found` to stderr and return
1. A model call that fails (`llm-client` `LlmError`) prints
`factpull: model call failed (<category>): <message>` to stderr and
returns 1.

## Test fixtures

A test that creates the conversation tables itself maps logical types to
DuckDB types as `string` → `VARCHAR`, `bigint` → `BIGINT`,
`decimal(p,s)` → `DECIMAL(p,s)`, `timestamp_tz` → `TIMESTAMPTZ`.

Tests make a workspace with a `factpull.toml` whose `[output]` sets
`duckdb_path` inside `tmp_path`, and a fake `dmt`: an executable script in
`tmp_path`, named by `FACTPULL_DMT`, that appends its first argument to a
log file and exits 0, printing `Tests: 1 passed, 0 failed, 0 errored` for
`test`, unless a criterion says otherwise. A fake `dmt` creates no table
itself. Where a criterion says the test created tables in the DuckDB
file, or that the DuckDB file already has tables, the test creates them in a *template* DuckDB file
`<tmp_path>/template.duckdb`, and the fake `dmt`, when its first
argument is `apply`, copies the template (every fake `dmt`, including
one a criterion describes with other behavior, does this) (when it exists) to the `path`
that `profiles.yml` in its working directory gives, the way a real
`dmt apply` creates the tables in the next database. Criteria that read
rows back read them from `duckdb_path`.

A criterion may replace `record-loader`'s `empty_tables` or `load` with
a stub recording its calls, patched with `monkeypatch.setattr` on the
module dependency loading gives for the build's `repo_root`. A fake `dmt`
that *refuses once* copies `<tmp_path>/refused.json`, while it exists,
to `target/plan.json` on `plan`, deletes it and exits 2; other `plan`s
write `{"steps": []}` and exit 0.
