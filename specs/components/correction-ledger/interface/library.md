# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `correction_ledger.py`.

```
read(ledger_dir: str) -> list[dict]
append(ledger_dir: str, records: list[dict]) -> None
correction_id(target: dict, verb: str, value: str | None, actor: str) -> str
in_force(records: list[dict]) -> list[dict]
apply(ledger, current: dict[str, str], records: list[dict], *, repo_root: str = ".") -> Applied
status_row(record: dict, status: str, reason: str | None) -> dict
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
of `VERBS`, `value` the right value (a value as above; `None` for
`not_a_fact`). `target` is one of:

- a **statement** `{"kind": "statement", "source_id", "claim_id",
  "message_id", "stated_value", "quote"}`, for a fact read from a
  conversation or document (`message_id` may be `None`);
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

An observation is *active* when its run's `content_hash` equals
`current[<its run's source_id>]`. For each statement correction in force,
its *matches* are the active observations whose run's `source_id`,
`claim_id`, `message_id` and value equal the target's `source_id`,
`claim_id`, `message_id` and `stated_value`.

- Two or more corrections in force whose targets are equal and whose
  `verb` or `value` differ are *disputed*: none applies, each gets status
  `disputed`, and `disputes` gets one entry `{"claim_key", "source_id",
  "corrections"}`, in the form `discrepancy-detector` takes: the
  `claim_key` of the target's first active observation with its
  `source_id` and `claim_id` (else of its first observation in the
  ledger), the target's `source_id`, and per correction, in order of first
  record, `{"correction_id", "actor", "at", "note", "value"}`.
- Otherwise, with matches, it is `applied`. For `source_wrong` and
  `misread` each match becomes a copy whose fact `value` is the
  correction's `value`, plus `stated_value` (the fact's value before)
  and `correction_id`; for `not_a_fact` the matches are left out. `notes`
  maps each match's `claim_key` to `source corrected: <id>`,
  `misread: <id>` or `not a fact: <id>`.
- Without matches it is `not_applied`, with `reason`:
  `source_now_agrees` when an active observation with that source,
  `claim_id` and `message_id` now states the correction's `value`;
  `source_now_states <value>` when one states another value (the first in
  ledger order); else `statement_gone`.

A `missing` correction in force whose `source_id` is in `current` is
`applied`: one run `{"run_id": "correction:<id>", "kind": "correction",
"source_id", "content_hash": current[source], "model": None,
"prompt_version": None, "pass_no": 1, "output_digest": None,
"started_at": <its at>}` and one observation `{"observation_id":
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
