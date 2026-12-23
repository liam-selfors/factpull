# Library

One module file, `fact_ledger.py`.

```
claim_key(fact: dict) -> str
normalize(text: str | None) -> str
run_id(source_id: str, content_hash: str, model: str, prompt_version: str, pass_no: int, output_digest: str) -> str
observation_id(run_id: str, fact: dict) -> str
append(ledger_dir: str, runs: list[dict], observations: list[dict], events: list[dict]) -> None
read(ledger_dir: str) -> Ledger
remove(ledger_dir: str, observation_ids: set[str], event_ids: set[str]) -> tuple[int, int]
FILES = ("runs.jsonl", "observations.jsonl", "audit.jsonl")
class LedgerError(Exception)
```

`Ledger` is a dataclass (`eq=True`) with fields `runs`, `observations`,
`events` (lists of dicts, in file order). A fact here is a dict in the
form `fp-records` `to_dict` gives (`kind`, `entity_type`, `entity_name`,
`attribute`, `value`, `value_type`, `target_type`, `target_name`,
`relation`, `evidence`).

## Records

- Run: `{"run_id", "kind", "source_id", "content_hash", "model",
  "prompt_version", "pass_no", "output_digest", "started_at"}`; `kind`
  is `extract`; `output_digest` identifies what the run returned, so a
  repeated extraction that returns something new is a new run.
- Observation: `{"observation_id", "run_id", "claim_key", "fact",
  "message_id"}`.
- Event: `{"event_id", "at", "discrepancy_id", "action", "actor",
  "note", "value", "fingerprint"}`; `action` is one of `opened`,
  `reopened`, `closed`, `resolved`, `accepted`; `actor` is `rule:<name>`,
  `person:<name>` or `agent:<name>`; `note`, `value` and `fingerprint` may
  be `null`.

## Keys

`normalize(t)`: `None` gives `""`; otherwise `str.casefold`, each run of
whitespace replaced by one space, stripped.

`claim_key(fact)` joins with `|`: for `entity`, `entity`, the entity
type and the normalized name; for `attribute`, `attribute`, the entity
type, the normalized name and the normalized attribute; for
`relationship`, `relationship`, the entity type, the normalized name,
the normalized relation, the target type and the normalized target name.
The value is never part of the key. `claim_key` reads only `kind` and
the fields its kind's key uses; other keys may be absent and are
ignored.

`run_id(...)` is the first 16 lowercase hex characters of the SHA-256 of
the six arguments joined by `|` (`pass_no` written with `str`).
`observation_id(run_id, fact)` is the first 16 hex characters of the
SHA-256 of `run_id + "|" + json.dumps(fact, sort_keys=True,
separators=(",", ":"), ensure_ascii=False)`.

## Files

`ledger_dir` holds the three `FILES`, each UTF-8 JSON Lines: one record
per line, `json.dumps(record, ensure_ascii=False, sort_keys=True)`
followed by `\n`. `append` creates the directory and any missing file,
then adds, in order, the runs whose `run_id` is not yet in `runs.jsonl`,
the observations whose `observation_id` is not yet in
`observations.jsonl`, and every event; it never rewrites a line. `read`
returns empty lists for missing files, skips blank lines, and raises
`LedgerError` naming the file and 1-based line for a line that is not a
JSON object.

## Removing records

`remove` is the one exception to append-only, for `factpull erase`. It
rewrites `observations.jsonl` without the lines whose record's
`observation_id` is in `observation_ids`, then `audit.jsonl` without
those whose `event_id` is in `event_ids`, and returns how many lines it
removed from each. Every other line is kept byte for byte, in order;
`runs.jsonl` is not touched. Each file is rewritten by writing the kept
lines to `<file>.tmp` in the same folder, flushing and `os.fsync`ing
it, and moving it over the file with `os.replace`; a file with nothing
to remove, or missing, is not touched, and no `.tmp` file is left
behind. A line that is not a JSON object raises `LedgerError` as `read`
does, before any file is changed. So a process killed during `remove`
leaves each file either as it was or without the removed lines, and
calling `remove` again finishes the job.
