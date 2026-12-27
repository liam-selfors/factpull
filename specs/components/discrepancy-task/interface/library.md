# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `discrepancy_task.py`.

```
main(argv: list[str], *, repo_root: str = ".", now: str | None = None, ask=None) -> int
default_actor() -> str
event_id(discrepancy_id: str, action: str, at: str) -> str
statements(workspace: str, *, repo_root: str = ".") -> list[dict]
statement_id(target: dict, *, repo_root: str = ".") -> str
same_value(a: str | None, b: str | None, *, repo_root: str = ".") -> bool
record(ledger_dir: str, items: list[dict], *, actor: str, now: str, repo_root: str = ".") -> list[dict]
class TaskError(Exception)
STATUS_BY_ACTION = {"opened": "open", "reopened": "open", "resolved": "resolved", "accepted": "accepted", "closed": "closed"}
```

`fp-config` (`find_workspace`, `load_config`, `ConfigError`) and
`fact-ledger` (`read`, `append`, `LedgerError`), `correction-ledger` (`read`,
`append`, `correction_id`, `in_force`, `CorrectionError`) and
`fact-ledger`'s `normalize`, and `discrepancy-detector`'s `canonical`, are reached through
dependency loading with `repo_root`. The ledger directory is
`<workspace>/.factpull/ledger`. `now` is the current UTC time written
`YYYY-MM-DDTHH:MM:SSZ`; when `None`, it is taken from the clock.

## Arguments

`argv[0]` is the verb, `discrepancies`, `resolve` or `correct` (see "Correct").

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

After the rows, unless `--kind` names another kind, and only when
`correction-ledger` `read(ledger_dir)` holds a record, come the readings
corrections do not cover: one item per dict of `correction-ledger`
`uncovered(ledger_dir, <every observation row as a dict by column>,
<current, as in "Statements">)` (without `state.json`, the
`content_hash` of each source's latest `extraction_run` row), with
`discrepancy_id` `<correction_id>/<observation_id>`, `kind`
`uncovered_reading`, `status` `open`, `entity_type` and `entity_name`
the dict's, `subject` its `attribute`, `observed_values` its `value`,
`suggested_check` its `message`, one evidence item, its observation, and
in JSON `claim_key` that observation's, `target_name` and
`current_value` `None`, `source_ids` `[<its source_id>]`, `opened_at`
`None`, `support` and `runs` 0. They are open whatever `--all` says,
and are counted in the last line.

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
`default_actor()`), `note` (NOTE, default `None`), `value` and `fingerprint`:
the `fingerprint` of the last ledger event for ID whose `fingerprint`
is not `None`, else `"|".join(<the row's observed_values split at " / ">)`.
`event_id(discrepancy_id, action, at)` is the first 16 lowercase hex
characters of the SHA-256 of `discrepancy_id + "|" + action + "|" + at`,
as `discrepancy-detector` makes its own. The event is written with
`fact-ledger` `append(ledger_dir, [], [], [event])`, and stdout is
`Recorded <action> for <ID>. The next build applies it.\n`. Return 0.

## Correct

`default_actor()` is `person:` followed by `getpass.getuser()`, or
`person:unknown` when that raises; it is the default `ACTOR` of `resolve`
and `correct`, so a record says who decided.

`argv[0]` `correct` takes, besides `--note NOTE` (required), `--actor
ACTOR` and `--workspace DIR`, one of these forms:

- `NAME ATTRIBUTE [VALUE]`: the statements of an attribute, by the
  entity's name;
- `--id OBSERVATION_ID [VALUE]`: one statement, by an `observation`
  table id (for scripts and agents);
- `--cell TABLE KEY COLUMN [VALUE]`: a table cell, by the per-type
  table's name, the row's key and the column;
- `--missing NAME ATTRIBUTE VALUE --type ENTITY_TYPE --source SOURCE
  --quote QUOTE [--message MESSAGE_ID]`: a fact the source states that
  was not extracted;
- `--same ID ID`: two facts are one, or `--different ID ID`: one fact is
  two (see "Same and different");
- `--withdraw CORRECTION_ID`: undo a correction or such a decision.

and, only with the first three, at most one verb:
`--source-wrong` (the source is wrong; VALUE required), `--misread`
(Factpull misread the source; VALUE required; not for `--cell`) or
`--not-a-fact` (no VALUE; not for `--cell`). A VALUE or NOTE that is
empty or only whitespace counts as missing. Any other combination prints
`factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE] | --cell TABLE KEY COLUMN [VALUE]) [--source-wrong | --misread | --not-a-fact] --note NOTE [--actor ACTOR] [--workspace DIR] | factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE --source SOURCE --quote QUOTE [--message ID] --note NOTE | factpull correct (--same | --different) ID ID --note NOTE | factpull correct --withdraw CORRECTION_ID --note NOTE\n`
to stderr and returns 3.

**Without a verb**, `ask` is called (when `None`: when `sys.stdin.isatty()`,
a function that prints its question to stdout and returns a line read
from stdin, stripped; else none) with the question `What is wrong with
it?\n  1. The source is wrong\n  2. Factpull misread the source\n  3. It
isn't a fact at all\nChoose 1, 2 or 3: `; `1`, `2` or `3` choose
`source_wrong`, `misread` or `not_a_fact`; anything else, or no way to
ask, prints `factpull: say what is wrong: --source-wrong VALUE (the
source is wrong), --misread VALUE (Factpull misread it) or --not-a-fact
(it isn't a fact at all)` to stderr and returns 3, recording nothing.
`ask` is never called for `--cell`, whose verb is always `source_wrong`.

**Statements.** The database is read as for `discrepancies`. An
observation's *stated value* is its `stated_value` when the table has
that column and it is not null (a correction applied to it, and `value`
is the corrected one), else its `value`. An observation is *current* when its `run_id` is in `discrepancy-detector`
`active_runs(<fact-ledger read(ledger_dir)>.runs, <current>)`, the rule
the build uses, with `<current>` the JSON object in
`<workspace>/.factpull/state.json` (the last build's source hashes); only
without that file, when its run is, among the `extraction_run` rows of
its `source_id` and `pass_no`, the one with the latest `started_at`
(then only `run_id`, `source_id`, `pass_no` and `started_at` of
`extraction_run` are read, so a table without `content_hash` works). A
source put back to an earlier version so shows that version's
statements. The statements of `NAME ATTRIBUTE` are the current
`attribute` observations whose `normalize(entity_name)` and
`normalize(attribute)` equal those of NAME and ATTRIBUTE. A statement is
a group of current attribute observations with equal `source_id`,
`message_id`, stated value (written `canonical(normalize(<it>))`),
`normalize(entity_name)` and `normalize(attribute)`, whatever their
quotes, claim IDs and entity types, so every pass's reading of one
message is one statement, as a correction covers them all; only when one run holds two observations of a group with
different `normalize(entity_type)`s (two things of different types in
one sentence) is the group split by entity type. A statement is shown by
its first observation's id and that observation's stated value. With a
VALUE, statements whose stated value equals `canonical(normalize(VALUE))`
already state it and are left out (they need no correction), so `1,000`
already states `1000`.

- **One statement:** it is the target.
- **Several:** nothing is recorded; stdout lists one line per statement,
  `<observation_id>  <source_id>  <sender>  <sent_at>  "<quote>"  =
  <stated value>`, then `Name one: factpull correct --id <first observation_id>
  ...`, and it returns 1. `<sender>` and `<sent_at>` are those columns of
  the row of the `message` table whose `message_id` equals the
  observation's `message_id` (matched on `message_id` alone); each is
  `-` when the observation has no `message_id`, the database has no
  `message` table, no row matches, or the value is null. A `sent_at`
  read as a date and time is written in UTC as `YYYY-MM-DDTHH:MM:SSZ`
  (one without a time zone counts as UTC), whatever the local time
  zone; any other value as text.
- **None:** stderr says `factpull: no statement of <ATTRIBUTE> for "<NAME>"`
  and, when there are other entity names, `; closest: <names>` (difflib
  `get_close_matches` of the name against the distinct entity names, n=5,
  cutoff 0.6, joined by `, `); it returns 1. When every statement already
  states VALUE it says `factpull: every statement of <ATTRIBUTE> for
  "<NAME>" already says <VALUE>` and returns 1.

`--id OBSERVATION_ID` targets that observation's statement; an id not in
the `observation` table prints `factpull: no observation <id>` and
returns 1.

A statement's target is `{"kind": "statement", "source_id",
"message_id", "quote", "stated_value", "entity_name", "attribute",
"entity_type"}` from its first observation, `stated_value` being that
observation's stated value, with `entity_type` `None`
unless its group was split by entity type.

**Cells.** The cell is the `factpull_provenance` row whose `entity` is
TABLE, `entity_key` KEY and `field` COLUMN; with none, `factpull: no cell
<COLUMN> in row <KEY> of <TABLE>` and 1. When TABLE's first column is
named `<TABLE>_key` (the row number Factpull adds to a table without a
key column), it prints `factpull: <TABLE> has no key column, so its rows
have no lasting name; correct a table with a key column` and returns 1.
Its target is `{"kind": "cell", "source_id", "table": TABLE, "row_key":
KEY, "column": COLUMN, "stated_value": <its quote>}`: the cell as the
source states it.

**Missing.** The target is `{"kind": "missing", "source_id": SOURCE,
"message_id": MESSAGE_ID or None, "quote": QUOTE, "entity_type": TYPE,
"entity_name": NAME, "attribute": ATTRIBUTE}`.

**Same and different.** Each ID names a claim ID: that of the
`observation` row whose `observation_id` it is; else itself, when an
`observation` row has it as `claim_id`; else the `claim_id` of the first
`claim` row whose `group_id` it is. A claim ID counts only when it has an
observation of kind `attribute` whose `claim_key` is in the `claim` table;
otherwise the error is `factpull: no fact <ID>; name an attribute's
observation_id, claim_id or group_id`, 1. Its *label* is `<entity_type>
"<entity_name>" <attribute> (<source_id>)`, and its *wording* is
`entity_type`, `normalize(entity_name)` and `normalize(attribute)`, all of
its first such observation in the table's order. *a* is the one of the two
whose first observation comes first, *b* the other. Their facts are one
when the `claim` rows of their observations share a `group_id`.

The verb is `same` or `different`, the value `None` and the target
`{"kind": "link", "source_id", "claims": <the two, sorted>, "labels":
<their labels, in that order>}`, with the `source_id` of the first of
`claims`. It is recorded as below, unless, and only when neither that
decision nor the opposite one by the same actor (the same target, the
other verb) is in force, one of these holds. Each prints one line to
stderr, returns 1 and records nothing:

- the two IDs are one: `factpull: <label> is one claim; its readings can't
  be separated or joined`, with, for `--different`, `. Correct a statement
  that is about something else with --not-a-fact` after it;
- `--same`, and the facts are one: `factpull: they are already one fact`;
- `--different`, and they are not: `factpull: they are already separate
  facts`.

stdout is `Recorded same <id>: <a's label> and <b's label> are one fact.
The next build applies it.\n`, or `Recorded different <id>: <a's label>
and <b's label> are different facts. The next build applies it.\n`,
followed, for `different`, for each other claim ID with an observation in
their fact, in order of first observation, by `  <its label> stays with
<label>\n`: *b*'s when its wording is *b*'s and not *a*'s, else *a*'s, as
`claim-linker` divides them. Then, for each discrepancy id
`discrepancy_id(kind, <claim_key>)` of a `kind` in `VALUE_KINDS` and the
claim keys of the facts concerned, in the `claim` table's order, whose
last ledger event is `resolved`: `The decision that the value is <its
value> doesn't carry over.\n`, since a joined or separated fact is
decided on its own.

**Recording.** The record is `{"correction_id": correction_id(target,
verb, value, actor), "at": now, "action": "corrected", "actor", "note",
"verb", "target", "value"}` with `value` VALUE as typed, without
surrounding whitespace (`None` for `not_a_fact`), so the tables show the
person's own spelling. When that id is
already in force, nothing is appended and stdout is `Already recorded:
<id>.\n`. When the same actor has another correction in force with an
equal target (for statements, targets that `correction-ledger` takes as
about one statement by themselves), a `withdrawn` record for it (same fields, `action`
`withdrawn`, `at` now) is appended first, in the same `append`. stdout is
`Recorded <verb> <id>: <what> now reads <value or "not a fact">. The
next build applies it.\n`, where `<what>` is `<source_id> "<quote>"` for
a statement or a missing fact, and `<TABLE> <KEY> <COLUMN>
(<stated_value>)` for a cell (`forecast ALD-1 value (10000)`), and it
returns 0.

A value a person chose with `resolve --value` beats every statement, so
a correction of the statement that gave it would change nothing. When
`source_wrong`, `misread` or `not_a_fact` is recorded for a statement,
each discrepancy id `discrepancy_id(kind, <the claim_key of the
statement's first observation>)`, for `kind` in `VALUE_KINDS`, whose last
ledger event is `resolved` with a `value` equal to the stated value (both
written `canonical(normalize(...))`) also gets a `reopened` event, as
`resolve --reopen` records it, with the same `at` and `actor` and note
`corrected: <correction id>`, and stdout then has the line `The decision
that the value is <the event's value> no longer counts.\n`. A
correction to the same value reopens nothing.

`--withdraw CORRECTION_ID`: when the id is in force, a `withdrawn` record
(its last record's fields, `action` `withdrawn`, `at` now, `actor`, `note`
the given ones) is appended and stdout is `Withdrew <id>. The next build
uses the statement as stated.\n` (for `same` and `different`, `Withdrew
<id>. The next build matches those facts without it.\n`); else `factpull: no correction <id> in
force` to stderr and 1.

A `CorrectionError` prints `factpull: <message>` to stderr and returns 1.

## Statements for other tasks

`corrections-task` corrects many statements at once by the same rules,
through these functions; `correct` uses the same ones.

`statement_id(target)` names a statement target: `s:` followed by the
first 16 lowercase hex characters of the SHA-256 of `"statement|" +
json.dumps([source_id, message_id, <stated_value written
canonical(normalize(...))>, normalize(entity_name),
normalize(attribute), <normalize(entity_type), or None>],
ensure_ascii=False)`. The prefix keeps a spreadsheet from reading it as a
number. `same_value(a, b)` is whether both are `None`, or neither is and
`canonical(normalize(a)) == canonical(normalize(b))`.

`statements(workspace)` returns every statement of "Statements" above,
for every name and attribute, one dict each, in order of first
observation (the `observation` table's order, by `rowid`):
`{"statement": <its target's statement_id>, "target", "claim_key": <the
first observation's>, "claim": <the group_id of the claim row with that
claim_key, else None>, "entity_type": <the first observation's>,
"sender", "sent_at"}`, the last two as a listing shows them. Where
`correct` would print an error about the workspace, the configuration or
the database, it raises `TaskError(message)`, whose `code` attribute is
the exit code.

`record(ledger_dir, items, actor=actor, now=now)` records each item
`{"target", "claim_key", "verb", "value", "note"}` in order as
"Recording" states, an earlier item counting as in force for a later
one, all their correction records in one `append` and then all their
`reopened` events in one. It returns one dict per item:
`{"correction_id", "already": <whether that id was in force>,
"replaced": <the ids withdrawn for it>, "reopened": <the values of the
decisions it reopened>}`. With nothing to record it writes nothing.
