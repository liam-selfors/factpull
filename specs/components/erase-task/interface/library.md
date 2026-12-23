# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `erase_task.py`.

```
main(argv: list[str], *, repo_root: str = ".") -> int
COMMON = 50
```

`argv` is `["erase"]` followed, in any order, by exactly one of `--key
TABLE KEY` and `--name TEXT`, and optionally `--yes` and `--workspace
DIR`. Anything else (no selector, both, a missing value, an unknown
option, an empty or blank TEXT) prints `factpull: usage: factpull erase
(--key TABLE KEY | --name TEXT) [--yes] [--workspace DIR]` to stderr and
returns 3 without reading any file.

## Steps

1. The workspace is `fp-config` `find_workspace(DIR or the current
   directory)`, the config `load_config(workspace)`; a `ConfigError`
   prints `factpull: <message>` and returns 3. Everything after runs
   inside `lock_workspace(workspace)`; a `WorkspaceBusy` prints
   `factpull: <message>` and returns 3.
2. **Choose** (nothing changes). `<L>` is `<workspace>/.factpull/ledger`.
   - The ledger: `fact-ledger` `read(<L>)` (empty when missing). The
     registry: each line of `<L>/claims.jsonl` that is a JSON object with
     `observation_id` and `claim_id` (other lines ignored here).
   - *Observations*: with `--name`, those for which `history-eraser`
     `match_name(TEXT, v)` is true for any `v` of the fact's
     `entity_name`, `attribute`, `str(value)` (when not `None`),
     `relation`, `target_name`, its evidence `quote`, and the
     observation's `claim_key`. With `--key claim K`: those whose
     registry `claim_id` is `K`. With `--key claim_value <K>|<v>`: those
     with registry `claim_id` `K` whose `str(value)` is `v`, or whose
     `entity_name`, lowercased with whitespace runs made one space and
     trimmed, equals the same of `v`. With `--key entity <type>|<name>`,
     or `--key <a per-type table> <type>|<name>`: those whose
     (`entity_type`, `entity_name.lower()`) or (`target_type`,
     `target_name.lower()`) is (`<type>`, `<name>`). Any other `--key`
     chooses no observation.
   - *Claim records*: the registry records of the chosen observations.
   - *Discrepancies*: the `discrepancy_id`s of the rows of the current
     DuckDB table `discrepancy` (for `duckdb`, when the file exists,
     opened read-only) whose `claim_key` is that of a chosen
     observation.
   - *Events*: ledger events whose `discrepancy_id` is a chosen
     discrepancy, and, with `--name`, those whose `note`, `value` or
     `fingerprint` matches.
   - *History*: when `config.output.history` is true or the history
     exists, `history-eraser` `erase(<target>, <duckdb_path>,
     <postgres_url>, name=TEXT or None, keys=<{TABLE: [KEY]} with
     --key, plus {"discrepancy": <chosen discrepancies>}>,
     claim_ids=<{K} for --key claim K, plus the registry claim_ids of the
     chosen observations when --key>, entity_keys=<{KEY} for --key on
     entity or a per-type table>)` without `apply`. A `HistoryError`
     prints `factpull: <message>` and returns 3.
   - *Cache files*: regular files under `<workspace>/.factpull/llm`, at
     any depth, whose bytes decoded as UTF-8 (errors replaced) match
     TEXT (`--name`), or contain, after NFC and `casefold`, the NFC
     `casefold` of a chosen observation's non-empty `quote` (`--key`).
   - *Leftovers*, which Factpull can rebuild: those that exist of
     `<duckdb_path>.next`, `<duckdb_path>.next.wal`,
     `<history file>.tmp`, `<history file>.tmp.wal` (for `duckdb`) and the
     folder `<project_dir>/target`.
3. **Preview**, to stdout, in this order:
   - With `--name`, when the chosen history versions, observations and
     events number more than `COMMON` together: `WARNING: "<TEXT>"
     matches <n> records. A common word matches far more than one person
     or thing: check the list below, or erase one thing with --key TABLE
     KEY.`
   - `history: <v> version(s) of <k> key(s) in <t> table(s)` (or
     `history: none kept`), then `  <table> <key>` for up to 20 keys, in
     table then key order.
   - `ledger: <o> observation(s), <r> claim record(s), <e> event(s)`,
     then for up to 20 observations, in ledger order, `  <observation_id>
     <source_id>: <quote>` (the quote's first 80 characters, newlines as
     spaces).
   - `caches: <c> file(s)`; `leftovers: <n> file(s) or folder(s) Factpull
     can rebuild`.
   - *Other copies* (below), one line each.
   - `found in sources: <ids>` (sorted, joined by `, `) when any: the
     chosen observations' evidence `source_id`s and, with `--name`, the
     files under the configured source paths whose text matches, by their
     path relative to the workspace with `/` (as `source-discovery` names
     them). Then
     `remove it from these sources too, or it comes back when they are
     read again`.
   - Without `--yes`: `Nothing was erased. Run again with --yes to erase
     it.` (or `Nothing matches.` when nothing at all was chosen), and
     return 0.
4. **Erase**, with `--yes`, in this order, each step finished before the
   next: the history (`erase(..., apply=True, factpull=<the factpull
   version>)`); `fact-ledger` `remove(<L>, <observations>, <events>)`;
   `claim-identity` `remove(<L>, <observations>)`; delete the cache
   files; delete the leftovers; delete `<workspace>/.factpull/build.json`
   when it exists (so the next build runs in full); append to
   `<workspace>/.factpull/erasures.jsonl` one line, `json.dumps({"at":
   <UTC ISO 8601>, "cache_files": c, "claim_records": r, "events": e,
   "factpull": <version>, "history_versions": v, "observations": o},
   sort_keys=True)`. Then print `Erased: history <v> version(s) of <k>
   key(s); ledger <o> observation(s), <r> claim record(s), <e> event(s);
   caches <c> file(s); leftovers <n>`, the other copies found again
   now, the sources lines as above, and last `Run factpull build to
   rebuild the database without it.` Return 0. An error in a step prints
   `factpull: <message>` and `factpull: erase stopped; run it again to
   finish` and returns 1; the steps before it stay done.

## Other copies

With `--name` only (with `--key`: the line `other copies are searched
with --name only`). Every regular file under the workspace except under
a configured source path, `<L>`, `<workspace>/.factpull/llm`, the
leftovers, and, in the preview only, the history file (which step 4
erases from). A file whose bytes 8 to 11 are `DUCK` is opened read-only
with `duckdb` and matches when any `VARCHAR` value of any table matches;
any other file matches when its bytes decoded as UTF-8 (errors ignored)
match. Each matching file gives `still in <path relative to the
workspace>: <advice>`:

- the DuckDB database: `the database; factpull build rebuilds it`;
- the history file: `the history; erase did not remove every copy`;
- under `<project_dir>`: `the dmt project; factpull build rewrites it`;
- under `<workspace>/exports`: `an export; delete it, or export again
  after rebuilding`;
- anything else: `not covered by erase; delete or edit it yourself`.

For `postgres` the line `the database (PostgreSQL): factpull build
rebuilds it; server backups and WAL archives are beyond Factpull's
reach` is printed whenever anything was chosen.
