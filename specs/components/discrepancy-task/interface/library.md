# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `discrepancy_task.py`.

```
main(argv: list[str], *, repo_root: str = ".", now: str | None = None) -> int
event_id(discrepancy_id: str, action: str, at: str) -> str
STATUS_BY_ACTION = {"opened": "open", "reopened": "open", "resolved": "resolved", "accepted": "accepted", "closed": "closed"}
```

`fp-config` (`find_workspace`, `load_config`, `ConfigError`) and
`fact-ledger` (`read`, `append`, `LedgerError`) are reached through
dependency loading with `repo_root`. The ledger directory is
`<workspace>/.factpull/ledger`. `now` is the current UTC time written
`YYYY-MM-DDTHH:MM:SSZ`; when `None`, it is taken from the clock.

## Arguments

`argv[0]` is the verb, `discrepancies` or `resolve`.

- `["discrepancies"]` followed, in any order, by `--json`, `--all`,
  `--kind KIND` and `--workspace DIR`.
- `["resolve"]` followed, in any order, by `ID` (the one argument that
  is neither an option nor an option's value), exactly one of `--value
  VALUE`, `--accept` and `--reopen`, and optionally `--note NOTE`,
  `--actor ACTOR` and `--workspace DIR`.

Arguments are checked before anything else is read. An unknown option,
an option missing its value, an option given twice, a second argument
that is not an option, a missing `ID`, or for `resolve` not exactly
one of `--value`, `--accept` and `--reopen`, prints exactly the verb's
usage line to stderr, prints nothing to stdout, and returns 3:

- `factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n`
- `factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) [--note NOTE] [--actor ACTOR] [--workspace DIR]\n`

## Errors

The workspace is `find_workspace(DIR or the current directory)` and the
config `load_config(workspace)`. Each error prints one line
`factpull: <message>\n` to stderr, nothing to stdout, and returns the
code given:

- a `ConfigError`: its message, 3;
- `output.target` not `duckdb`: `discrepancies supports only the duckdb
  target`, 3;
- no file at `output.duckdb_path`: `no database at <path>; run factpull
  build first`, 1;
- the database has no `discrepancy` table: `no discrepancies in <path>;
  build with conversation or document sources first`, 1;
- `resolve` with an `ID` that is not a `discrepancy_id` of the
  `discrepancy` table: `no discrepancy <ID>`, 1;
- `resolve --value` on a discrepancy where a value has no effect: its
  row's `kind` is none of `value_conflict`, `superseded` and
  `low_support` (`discrepancy-detector`'s `VALUE_KINDS`), or
  its claim (the `claim` table's row with its `claim_key`) is not of
  kind `attribute` (or has no row): `--value has no effect on this <kind>
  discrepancy; use --accept to confirm it or --reopen to reopen it`
  followed, when the claim is an attribute claim that has another
  discrepancy row of one of those kinds, by `, or set the value on
  <that row's discrepancy_id> (<its kind>)` (the first such row in
  the table's order), 3. So `--value` never records a value that no
  build would apply. `--accept` and `--reopen` apply to every kind.
- a `duckdb` error or a `LedgerError`: `str()` of it with each run of
  whitespace holding a newline replaced by one space, stripped, 1.

The database is opened with `duckdb.connect(path, read_only=True)` and
its tables are read from the `main` schema.

## Listing

Each row of `discrepancy` is joined to the `claim` row with the same
`claim_key`. Its status is `STATUS_BY_ACTION[action]` of the last event,
in ledger order, of `fact-ledger` `read(ledger_dir).events` whose
`discrepancy_id` is the row's; with no such event, the row's own
`status`. Without `--all` only rows whose status is `open` are listed;
with `--kind KIND` only rows whose `kind` equals `KIND`. Rows are
ordered by `kind` in the order `unstable`, `value_conflict`,
`superseded`, `low_support`, `dropped`, `contradiction`,
`cross_source`, then by `discrepancy_id`.

A row's evidence is one item per `discrepancy_observation` row of its
`discrepancy_id`, joined to its `observation` row, ordered by
`observation_id`: `observation_id`, `source_id`, `message_id`,
`location`, `quote` and `confidence` (a float).

## Text output

For each listed row, in order:

```
<discrepancy_id>  <kind>  <status>  <entity_type> "<entity_name>"
  values: <observed_values>
  check: <suggested_check>
  evidence: <source_id> [<where>]: "<quote>"
```

with one `evidence:` line per evidence item, where `<where>` is
`message <message_id>` when it has one, else its `location`. A
`subject` that is not `None` is added to the first line as ` <subject>`
after the closing quote. Then a last line: `<n> discrepancies` when
`--all` is not given, `<n> discrepancies (all statuses)` when it is
(`1 discrepancy` and `1 discrepancy (all statuses)` for one). Return 0.

## JSON output

With `--json`, stdout is exactly `json.dumps(items, ensure_ascii=False,
indent=2) + "\n"`, where `items` holds, per listed row in order, a dict
with these keys in this order: `discrepancy_id`, `kind`, `status`,
`claim_key`, `entity_type`, `entity_name`, `subject`, `target_name`,
`current_value`, `values` (the `observed_values` split at `" / "`),
`source_ids` (the `source_ids` split at `", "`), `suggested_check`,
`opened_at` (the database value's `isoformat()`, or `None`), `support`
and `runs` (ints), and `evidence` (a list of dicts with the evidence
item's keys in the order above). Return 0.

## Resolve

`--value VALUE` records action `resolved` with `value` VALUE; `--accept`
records `accepted` and `--reopen` records `reopened`, both with `value`
`None`. The event is a dict with exactly the keys `event_id`, `at`
(`now`), `discrepancy_id` (ID), `action`, `actor` (ACTOR, default
`person:cli`), `note` (NOTE, default `None`), `value` and `fingerprint`:
the `fingerprint` of the last ledger event for ID whose `fingerprint`
is not `None`, else `"|".join(<the row's observed_values split at " / ">)`.
`event_id(discrepancy_id, action, at)` is the first 16 lowercase hex
characters of the SHA-256 of `discrepancy_id + "|" + action + "|" + at`,
as `discrepancy-detector` makes its own. The event is written with
`fact-ledger` `append(ledger_dir, [], [], [event])`, and stdout is
`Recorded <action> for <ID>. The next build applies it.\n`. Return 0.
