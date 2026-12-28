# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `correction_ledger.py`.

```
read(ledger_dir: str) -> list[dict]
append(ledger_dir: str, records: list[dict]) -> None
correction_id(target: dict, verb: str, value: str | None, actor: str) -> str
in_force(records: list[dict]) -> list[dict]
apply(ledger, current: dict[str, str], records: list[dict], *, texts: dict | None = None, repo_root: str = ".") -> Applied
status_row(record: dict, status: str, reason: str | None) -> dict
uncovered(ledger_dir: str, observations: list[dict], current: dict[str, str], *, repo_root: str = ".") -> list[dict]
entity_type(*, name: str = "correction", repo_root: str = ".") -> EntityType
batch(rows: list[dict], *, name: str = "correction", repo_root: str = ".") -> RowBatch
FILE = "corrections.jsonl"
VERBS = ("source_wrong", "misread", "not_a_fact", "missing")
STATUSES = ("applied", "not_applied", "disputed", "withdrawn")
class CorrectionError(Exception)
class Applied
```

`ledger` is a `fact-ledger` `Ledger` whose observations already hold
`claim_id`; `normalize` and `claim_key` are `fact-ledger`'s and
`canonical` is `discrepancy-detector`'s; `EntityType` and `Field` are
`fp-records`', `RowBatch` is `record-loader`'s; all reached through
dependency loading with `repo_root`. A *value* is written
`canonical(normalize(str(v)))` (booleans as `true`/`false`); every
comparison of values below, a target's `stated_value` and a
correction's `value` included, compares both sides written so (`10,000`
equals `10000`).

## Records

`<ledger_dir>/FILE` is UTF-8 JSON Lines written like `fact-ledger`'s
files (`json.dumps(record, ensure_ascii=False, sort_keys=True)` and
`\n`; never rewritten). `read` returns its records in order, `[]` for a
missing file, and raises `CorrectionError` naming the file and 1-based
line for a line that is not a JSON object with the fields below. `append`
creates the directory and file when needed and adds the records in one
write, then flushes and `os.fsync`s.

A record is `{"correction_id", "at", "action", "actor", "note", "verb",
"target", "value"}`: `action` `corrected` or `withdrawn`, `actor`
`person:<name>` or `agent:<name>`, `note` the reason (text), `verb` one
of `VERBS`, `value` the right value as the person wrote it (`Jane Smith`,
`1,000`; `None` for `not_a_fact`). `target` is one of:

- a **statement** `{"kind": "statement", "source_id", "message_id",
  "quote", "stated_value", "entity_name", "attribute", "entity_type"}`,
  for a fact read from a conversation or document: a property of a named
  thing as one sentence states it (`message_id` may be `None`;
  `entity_type` is `None` unless the person had to choose between two
  things of different types that one reading found in that sentence);
- a **cell** `{"kind": "cell", "source_id", "table", "row_key",
  "column", "stated_value"}`, for a table cell (`table` the per-type
  table's name, `row_key` the row's `entity_key`, `column` its field);
- a **missing** fact `{"kind": "missing", "source_id", "message_id",
  "quote", "entity_type", "entity_name", "attribute"}` (verb `missing`).

`correction_id(target, verb, value, actor)` is the first 16 lowercase
hex characters of the SHA-256 of `"correction|" + json.dumps([target,
verb, value, actor], sort_keys=True, ensure_ascii=False)`. So the same
person correcting the same statement the same way gets the same id, and
someone else gets another.

`in_force(records)`: for each `correction_id`, in order of its first
record, its last record, when that record's `action` is `corrected`.

## Applying to a build

`apply(ledger, current, records)` returns `Applied`, a dataclass with
`runs`, `observations` (the ledger's, changed as below, in order, with
added ones last), `statuses` (one `status_row` per correction id, in
order of first record), `notes` (claim key to the closing note of the
correction that changed it) and `disputes` (see below), in that order. The input is not changed.

An observation is *active* when its run is in `discrepancy-detector`
`active_runs(ledger.runs, current)`. An attribute observation *reads*
a statement target when its run's `source_id`, its `message_id` and
evidence `quote` equal the target's, `normalize` of its `entity_name`
and `attribute` equal those of the target's, and, when the target's
`entity_type` is not `None`, so does `normalize` of its `entity_type`;
its claim ID and, otherwise, its entity type do not matter, so every
pass's reading of the sentence is covered. For each statement correction
in force, its *matches* are the active observations whose value equals
its `stated_value` and that read its target, or would but for their
`quote`: another pass, or a later one, may quote the sentence
differently, and the value is what was corrected. Its *reason* is
`quote_changed` when none of them has the target's `quote`, else `None`.
When there are none, and no active observation has the target's source,
`message_id`, name and attribute (and type, when given), its matches are
instead the active observations whose value equals its `stated_value` and
that would read its target but for their `message_id`, with reason
`message_changed`: an edit renumbered a document's paragraphs, or an
export changed its message ids.

- Two corrections in force are *about one statement* when they have a
  match in common, or when their targets have equal `source_id` and
  `message_id`, `stated_value`s that are equal values, and equal
  `normalize`d names, attributes and types; a third that is about one
  statement with either joins them. When the `verb`s or the `value`s
  (compared as values) of the corrections about one statement differ,
  they are *disputed*: none applies, each gets status
  `disputed`, and `disputes` gets one entry `{"claim_key", "source_id",
  "corrections"}`, in the form `discrepancy-detector` takes: the
  `claim_key` of the first match of the first of them that has one (else
  of the first observation in the ledger that reads the first one's
  target; with neither, there is no entry), that target's `source_id`,
  and per correction, in order of first record, `{"correction_id", "actor", "at", "note", "value"}`.
- Otherwise, with matches, it is `applied`, with its reason. For
  `source_wrong` and `misread` each match becomes a copy whose fact `value` is the
  correction's `value` (the first one's, as written, when several agree), plus `stated_value` (the fact's value before)
  and `correction_id` (the first one's, when several corrections agree);
  for `not_a_fact` the matches are left out. `notes`
  maps each match's `claim_key` to `source corrected: <id>`,
  `misread: <id>` or `not a fact: <id>`, with the same id.
- Without matches it is `not_applied`, with `reason`:
  `source_now_agrees` when an active observation with the target's
  source, `message_id`, name and attribute (and type, when given), as in
  "reads" but with any quote, now states the correction's `value`;
  `source_now_states <value>` when one states another value (the first in
  ledger order; the value written as compared, `canonical(normalize(...))`,
  so `12,000` gives `source_now_states 12000`); else `statement_gone`.

A `missing` correction in force whose `source_id` is in `current`,
and whose quote is in `texts[(source_id, message_id)]`, else
`texts[(source_id, None)]` (casefolded, whitespace runs as one space;
true without `texts` or either key), is
`applied`: one run `{"run_id": "correction:<id>", "kind": "correction",
"source_id", "content_hash": current[source], "model": "correction",
"prompt_version": "correction", "pass_no": 1, "output_digest": <id>,
"started_at": <its at>}` (every field set, as the `extraction_run` table
needs; no model read it, and who entered the fact is the observation's
`entered_by`) and one observation `{"observation_id":
"correction:<id>", "run_id", "claim_key", "fact", "message_id",
"correction_id": <id>, "entered_by": <its actor>}` are added, the fact
an attribute fact with the target's `entity_type`, `entity_name`,
`attribute`, the correction's `value`, `confidence` 1.0 and evidence
`{"source_id", "quote", "location": None, "confidence": 1.0}`, and
`claim_key` its `claim_key`. Otherwise it is `not_applied`,
`statement_gone`. Cell corrections are matched by `table-ingest`; `apply`
leaves them out of `statuses`. Withdrawn corrections get status
`withdrawn`.

`status_row(record, status, reason)` is `{"correction_id", "verb",
"actor", "corrected_at": <at>, "note", "target": <the target's json.dumps
with sort_keys=True>, "source_id", "stated_value": <the target's, or
None>, "value", "status", "reason"}` from the correction's last
`corrected` record.

## Readings a correction does not cover

A pass can read one sentence as another name or attribute, which a
statement target does not cover. `uncovered(ledger_dir, observations,
current)` finds them in a built model: `observations` are rows of the
`observation` table as dicts by column name, and the current rows are
those whose `run_id` is in `discrepancy-detector` `active_runs(<fact-ledger
read(ledger_dir)>.runs, current)`. For each current row `c` with a
`correction_id` that has a record in force in `read(ledger_dir)`
(whose last `corrected` record is `r`), each current row `o` without a
`correction_id`, of kind `attribute`, with `c`'s `source_id` and
`message_id`, whose value equals `c`'s `stated_value` as values, and
that either has `c`'s `claim_key` (whatever its quote, as a correction
covers every quote of one message) or is about the same words, gives
one dict, in order of `c` then `o` (each `o` once per correction id).
Two rows are *about the same words* when one's `quote` contains the
other's, each with every run of whitespace written as one space and
casefolded, or when both have a `location` `chars <start>-<end>` and
the two ranges intersect. When `message_id` is `None`, `o` must be about
the same words. So the same number read from another sentence of the
message stays silent. The dict is `{"correction_id", "observation_id": <o's>,
"source_id", "entity_type", "entity_name", "attribute", "value": <o's
value as stated>, "message", "command"}`, with `command` `factpull
correct --id <o's observation_id> <r's value> --<r's verb with _ as -> --note
"<r's note>"` (no value for `not_a_fact`; the value as `shlex.quote`
writes it, and so the note, in place of the double quotes, when it holds
`"`, `\`, `$`, a backtick or a line break) and `message` `correction <id>
doesn't cover it: another reading in the same message states <value>:
<entity_type> "<entity_name>" <attribute>. Run: <command>`.

## The correction table

`entity_type(name=name)` is an `EntityType` named `name`, description
`None`, `source_ids` `[]`, with fields `correction_id string` (key),
`verb string` (`accepted_values` `VERBS`), `actor string`, `corrected_at
timestamp_tz`, `note string` null, `target string`, `source_id string`,
`stated_value string` null, `value string` null, `status string`
(`accepted_values` `STATUSES`), `reason string` null. `batch(rows,
name=name)` is a `RowBatch` for that entity with one row per status row,
in order, cells written as text (`None` stays `None`), and no
provenance.
