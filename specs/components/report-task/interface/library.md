# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `report_task.py`.

```
main(argv: list[str], *, repo_root: str = ".", now: str | None = None) -> int
DONE = ("done", "complete", "completed", "closed", "finished", "resolved", "cancelled", "canceled")
STATUS_BY_ACTION = {"opened": "open", "reopened": "open", "resolved": "resolved", "accepted": "accepted", "closed": "closed"}
```

`fp-config` (`find_workspace`, `load_config`, `ConfigError`) and
`fact-ledger` (`read`, `normalize`, `LedgerError`) are reached through
dependency loading with `repo_root`. The ledger directory is
`<workspace>/.factpull/ledger`. `now` is the current UTC time written
`YYYY-MM-DDTHH:MM:SSZ`; when `None`, it is taken from the clock. Today
is the date part of `now`.

## Arguments

`argv[0]` is the verb, `report`, `review` or `history`.

- `["report"]` followed, in any order, by `--since DATE`, `--until
  DATE`, `--json` and `--workspace DIR`. A `DATE` is exactly
  `YYYY-MM-DD` and a real calendar date.
- `["review"]` followed, in any order, by `--below CONFIDENCE`,
  `--json` and `--workspace DIR`. `CONFIDENCE` is a number that
  `float` reads, greater than 0 and at most 1; without `--below` it is
  `0.7`.
- `["history"]` followed, in any order, by `NAME` (the one argument
  that is neither an option nor an option's value), and optionally
  `--type TYPE`, `--json` and `--workspace DIR`.

The report's window is `since` to `until`, both included. With neither
option, `until` is today and `since` is 6 days before it; with only
`--since`, `until` is 6 days after it; with only `--until`, `since` is
6 days before it; with both, they are as given.

Arguments are checked before anything else is read. An unknown option,
an option missing its value, an option given twice, any other
argument, a missing `NAME`, a `DATE` or `CONFIDENCE` that is not as stated, or a `since`
after `until`, prints exactly the verb's usage line to stderr, prints
nothing to stdout, and returns 3:

- `factpull: usage: factpull report [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--json] [--workspace DIR]\n`
- `factpull: usage: factpull review [--below CONFIDENCE] [--json] [--workspace DIR]\n`
- `factpull: usage: factpull history NAME [--type TYPE] [--json] [--workspace DIR]\n`

## Errors

The workspace is `find_workspace(DIR or the current directory)` and the
config `load_config(workspace)`. Each error prints one line
`factpull: <message>\n` to stderr, nothing to stdout, and returns the
code given:

- a `ConfigError`: its message, 3;
- `output.target` not `duckdb`: `<verb> supports only the duckdb
  target`, 3;
- no file at `output.duckdb_path`: `no database at <path>; run factpull
  build first`, 1;
- the database lacks any of the tables `claim`, `observation`,
  `extraction_run` and `discrepancy`: `no claims in <path>; build with
  conversation or document sources first`, 1;
- `history` when no entity matches (see "History"): `no entity
  named <NAME>`, followed, when there are close names, by `; closest:
  <names joined by ", ">`, 1;
- a `duckdb` error or a `LedgerError`: `str()` of it with each run of
  whitespace holding a newline replaced by one space, stripped, 1.

The database is opened with `duckdb.connect(path, read_only=True)` and
its tables are read from the `main` schema, by the column names below
only. The tables `message` (`message_id`, `conversation_id`, `sent_at`),
`conversation` (`conversation_id`, `started_at`) and `claim_value`
(`claim_key`, `value`, `first_seen`) are read when they exist; a missing
one counts as having no rows.

## Current claims

- **Current runs.** For each `source_id` of `extraction_run`, its
  latest run is its row with the latest `started_at` (ties: the largest
  `run_id`) among those whose `kind`, when the table has that column, is not `correction` (a fact a person
  added is not a reading). A run is current when its `content_hash`,
  `model_name` and `prompt_version` equal those of the latest run of its
  source, and a `correction` run when its `content_hash` equals that
  run's.
- **Current observations.** The `observation` rows whose `run_id` is a
  current run's.
- **Current claims.** The `claim` rows whose `support` is greater than
  0, in table order (`rowid`).
- **Same entity.** Two claims name the same entity when their
  `normalize(entity_type)` and `normalize(entity_name)` are equal. A
  claim's subject is compared as `normalize(subject)`.
- **Evidence.** A claim's evidence is one item per current observation
  with its `claim_key`: `observation_id`, `source_id`, `message_id`,
  `location`, `quote` and `confidence` (a float). Its `where` is
  `message <message_id>` when it has one, else its `location`.
- **Other wordings.** A claim's other wordings are the `value`s of the
  `claim_value` rows with its `claim_key` whose `normalize(value)`
  differs from `normalize(entity_name)`, ordered by `first_seen`, then
  `value`: the other ways a joined claim was worded.
- **Said time.** An observation's said time is the `sent_at` of the
  `message` row whose `message_id` is its own; when that is `NULL` or
  there is no such row, the `started_at` of that message's
  `conversation` row; else it has none.
- **Named entities.** One per distinct pair of `normalize(entity_type)`
  and `normalize(entity_name)` among the current claims, in order of
  the pair's first current claim. It is the first current claim of
  `kind` `entity` with that pair when there is one. Otherwise it is an
  *implied* entity: the extraction gave only attributes or
  relationships of it. An implied entity's `claim_key` is `entity|<the
  pair's normalized type>|<the pair's normalized name>`, its
  `entity_type` and `entity_name` are its first current claim's, its
  observations are the current observations of all its current claims,
  and its `first_seen` is the earliest of theirs. A named entity's
  claims are the current claims of `kind` `attribute` or
  `relationship` naming the same entity. Its date and date source are those of its entity claim, or, for an implied entity, are found the same way from its observations and `first_seen`; an implied entity's evidence is one item per observation of its, ordered as evidence is, and it has no other wordings.
- **Date.** A claim's date is the UTC date, as `YYYY-MM-DD`, of the
  earliest said time of its current observations, with date source
  `said`; when none has one, the UTC date of the claim's `first_seen`,
  with date source `first_read`.
- **Open discrepancies.** A `discrepancy` row's status is
  `STATUS_BY_ACTION[action]` of the last event, in ledger order, of
  `fact-ledger` `read(ledger_dir).events` whose `discrepancy_id` is the
  row's; with no such event, the row's own `status`. An item's open
  discrepancies are the sorted `discrepancy_id`s of the rows whose
  status is `open` and whose `claim_key` is that of a current claim
  naming the same entity as the item.

## Report

- **Decisions.** The named entities with `normalize(entity_type)`
  `decision`, except retired ones, whose date
  is from `since` to `until`. A decision is retired when a current
  claim of `kind` `relationship`, `normalize(entity_type)` `decision`
  and subject `supersedes` has a `normalize(target_name)` equal to its
  `normalize(entity_name)`.
  - `attributes`: per current claim of `kind` `attribute` naming the
    same entity, in claim order, `{"name": subject, "value":
    current_value}`.
  - `decided_by`: the `target_name`s of the current claims of `kind`
    `relationship` with subject `decided_by` naming the same entity, in
    claim order, keeping the first of those whose `normalize`d names
    are equal.
  - Ordered by date, then `normalize(entity_name)`, then `claim_key`.
- **Open action items.** The named entities with
  `normalize(entity_type)` `action_item` whose date is not after
  `until` and that are not done.
  - `status`: the `current_value` of the first current claim, in claim
    order, of `kind` `attribute` with subject `status` naming the same
    entity, else `None`. An item is done when `normalize(status)` is in
    `DONE`.
  - `owner`: the `target_name`s of the current claims of `kind`
    `relationship` with subject `owned_by` naming the same entity, in
    claim order, joined by `, ` (keeping the first of names whose
    `normalize`d forms are equal); when there are none, the
    `current_value` of the first such attribute claim with subject
    `owner`; else `None`.
  - `due`: the `current_value` of the first such attribute claim with
    subject `due_date`, else `None`.
  - `overdue`: `due` is a `YYYY-MM-DD` date and is before `until`.
  - `new`: its date is from `since` to `until`.
  - Ordered: overdue items by `due`; then the other items whose `due`
    is a `YYYY-MM-DD` date, by `due`; then the rest, by date; each
    group's ties by `normalize(entity_name)`, then `claim_key`.
- Each decision's and item's evidence is ordered by said time (none
  last), then `observation_id`.

## Report text

```
Decisions and open action items, <since> to <until>

Decisions (<n>)
<decision lines>

Open action items (<n>, <k> overdue)
<item lines>
```

`, <k> overdue` is left out when `k` is 0. When there are no decisions
or no items, its lines are the one line `- none`. A decision's lines
are:

```
- <date>  <entity_name> (<name>: <value>; <name>: <value>), decided by <decided_by joined by ", ">
    "<quote>" <source_id> [<where>]
    also worded as: "<wording>", "<wording>"
    open discrepancies: <ids joined by ", ">
```

where `<date>` is followed by ` (first read)` when its date source is
`first_read`, the parenthesis is left out when it has no attributes,
`, decided by …` when `decided_by` is empty, and the last line when it
has no open discrepancies. The second line is its first evidence item,
left out when it has none; the `also worded as` line lists its other
wordings and is left out when it has none. An item's lines are:

```
- <entity_name>  owner: <owner>  due: <due>  status: <status>  OVERDUE  NEW
    "<quote>" <source_id> [<where>]
    also worded as: "<wording>", "<wording>"
    open discrepancies: <ids joined by ", ">
```

where `owner` and `due` are `-` when `None`, `  status: <status>` is
left out when `status` is `None`, `  OVERDUE` when not overdue, `  NEW`
when not new, and the last three lines as for a decision. Every line ends
with `\n`. Return 0.

## Report JSON

With `--json`, stdout is exactly `json.dumps(report, ensure_ascii=False,
indent=2) + "\n"`, where `report` has these keys in this order: `since`,
`until`, `decisions` and `action_items`. Each decision is a dict with
the keys `claim_key`, `name` (its `entity_name`), `date`,
`date_source`, `attributes`, `decided_by`, `open_discrepancies`,
`evidence` (a list of dicts with the evidence item's keys in the order
above, `where` not included) and `also_worded_as` (its other wordings, a
list); each item a dict with the keys `claim_key`, `name`, `date`,
`date_source`, `owner`, `due`, `status`, `overdue`, `new`,
`open_discrepancies`, `evidence` and `also_worded_as`, in those orders.
Return 0.

## Review

A current claim's confidence is the largest `confidence` of its current
observations. The listed claims are the current claims that have
current observations and whose confidence is below `CONFIDENCE`,
ordered by confidence, then `claim_key`. Each one's evidence is ordered by
`confidence`, largest first, then `observation_id`.

## Review text

For each listed claim, in order:

```
<claim_key>  <confidence>  <kind>  <entity_type> "<entity_name>" <subject> -> "<target_name>" = <current_value>
  evidence: <source_id> [<where>] <confidence>: "<quote>"
```

with one `evidence:` line per evidence item. Confidences are written
with `format(x, ".2f")`. ` <subject>` is left out when the subject is
`None`, ` -> "<target_name>"` when the target name is `None`, and ` =
<current_value>` unless `kind` is `attribute`. Then a last line `<n>
claims to review (best confidence below <c>)`, `1 claim to review (best
confidence below <c>)` for one, where `<c>` is `format(CONFIDENCE,
"g")`. Return 0.

## Review JSON

With `--json`, stdout is exactly `json.dumps(items, ensure_ascii=False,
indent=2) + "\n"`, where `items` holds, per listed claim in order, a
dict with these keys in this order: `claim_key`, `kind`, `entity_type`,
`entity_name`, `subject`, `target_name`, `current_value`, `confidence`
(a float) and `evidence` (a list of dicts with the evidence item's keys
in the order above). Return 0.

## History

The entities are the named entities whose `normalize(entity_name)`
equals `normalize(NAME)` and, with `--type`, whose
`normalize(entity_type)` equals `normalize(TYPE)`, in their order. When
there are none, the close names are `difflib.get_close_matches(
normalize(NAME), <the distinct normalize(entity_name)s of the named
entities, with --type only those of that type, sorted>, n=5,
cutoff=0.6)`, each written as the `entity_name` of the first named
entity with that normalized name. For each entity:

- `date` and `date_source` as in "Current claims".
- `replaced_by`: the `entity_name`s of the current claims of `kind`
  `relationship` with subject `supersedes`, the same
  `normalize(entity_type)`, and a `normalize(target_name)` equal to the
  entity's `normalize(entity_name)`, in claim order, keeping the first
  of names whose `normalize`d forms are equal.
- `open_discrepancies` as in "Current claims".
- `claims`: one per current claim of `kind` `attribute` or
  `relationship` naming the same entity, in claim order, with its
  timeline.

A claim's timeline has one entry per `observation` row with its
`claim_key`, current or not: `value` (the observation's `value` for an
attribute, its `target_name` for a relationship), `source_id`,
`message_id`, `location`, `quote`, `said` (its said time in UTC written
`YYYY-MM-DDTHH:MM:SSZ`, or `None`), `current` (whether its run is
current) and `stated` (the observation's `stated_value` when the table
has `stated_value` and `correction_id` columns and its `correction_id`
is not `None`: a correction changed what the source stated; else
`None`) and `entered_by` (the observation's `entered_by` when the table
has that column, else `None`: a person entered the statement). The
observation table's `value`, `target_name`, `stated_value`,
`correction_id` and `entered_by` columns are read for this verb only. Entries are ordered by said time (none
last), then `observation_id`. An entry whose `value`, `source_id`,
`message_id` and `location` all equal an earlier entry's is dropped,
and that earlier entry's `current` becomes true when the dropped one's
is.

## History text

For each entity, in order, with an empty line between entities:

```
<entity_type> "<entity_name>"  <date>  replaced by <replaced_by joined by ", ">
  open discrepancies: <ids joined by ", ">
  <claim line>
    <timeline lines>
```

where `<date>` is followed by ` (first read)` when its date source is
`first_read`, `  replaced by …` is left out when `replaced_by` is
empty, and the second line when there are no open discrepancies. A
claim line is `<subject>: <current_value>` for an attribute and
`<subject> -> "<target_name>"` for a relationship. Each timeline entry
is one line:

```
    <said>  <value>  <source_id> [<where>] "<quote>"  (earlier version)
```

where `<said>` is the said time written `YYYY-MM-DD HH:MM` (UTC) or
`undated`, `<value>` is `-` when `None` and is followed by
` (corrected; stated <stated>)` when `stated` is not `None` (so
`$48,000 (corrected; stated $84,000)`), or by ` (entered by
<entered_by>)` when `entered_by` is not `None`, and `  (earlier version)` is
left out when the entry is current. Return 0.

## History JSON

With `--json`, stdout is exactly `json.dumps(items, ensure_ascii=False,
indent=2) + "\n"`, where `items` holds, per entity in order, a dict with
the keys `claim_key`, `entity_type`, `name`, `date`, `date_source`,
`replaced_by`, `open_discrepancies` and `claims`; each claim a dict with
the keys `claim_key`, `kind`, `subject`, `target_name`,
`current_value` and `timeline`; each timeline entry a dict with the
keys in the order above. Return 0.
