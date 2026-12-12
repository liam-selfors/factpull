# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `ledger_pipeline.py`.

```
record_and_detect(extractions: list[dict], current: dict[str, str], *, ledger_dir: str, model_name: str | None,
                  now: str, reserved: list[str] = (), match_model: str | None = None, call=None,
                  cache_dir: str | None = None, repo_root: str = ".") -> LedgerBuild
output_digest(facts: list) -> str
LEDGER_TABLES: tuple[str, ...]
```

`LedgerBuild` is a dataclass (`eq=True`) with the fields of
`interface/data/LedgerBuild.md`, in that order. Each extraction is a
dict `{"source_id", "pass_no", "prompt_version", "facts"}`, where
`facts` is a list of `[fact, message_id]` pairs, `fact` a fact dict in
the `fp-records` `to_dict` form and `message_id` a string or `None`.
`current` maps each source id now in the workspace to its content hash.
`now` is a UTC time `YYYY-MM-DDTHH:MM:SSZ`. `fact-ledger`,
`claim-matcher`, `discrepancy-detector` and `ledger-modeler` are reached through
dependency loading with `repo_root` (from `<repo_root>/gen/<slug>/` when
it exists, else from the tool root, the parent of the `gen` directory
holding `ledger_pipeline.py`).

`LEDGER_TABLES` is `ledger-modeler`'s `FIXED`, written out as a literal tuple equal to it, so callers can keep
their own table names clear of the ledger's.

`output_digest(facts)` is the first 16 lowercase hex characters of the
SHA-256 of `json.dumps(facts, sort_keys=True, separators=(",", ":"),
ensure_ascii=False)`.

## Steps

1. `before = fact-ledger read(ledger_dir)`.
2. For each extraction, in order, one run: `run_id` from `fact-ledger`
   `run_id(source_id, current[source_id], model_name, prompt_version,
   pass_no, output_digest(facts))`, `kind` `extract`, `content_hash`
   `current[source_id]`, `model` `model_name`, `output_digest` as
   computed, `started_at` `now`, the other fields from the extraction.
   For each pair, in order, one observation: `observation_id`
   `observation_id(run_id, fact)`, `run_id`, `claim_key`
   `claim_key(fact)`, `fact`, `message_id`.
3. `append(ledger_dir, runs, observations, [])`, then `ledger =
   read(ledger_dir)`.
4. `matched = claim-matcher canonicalize(ledger, current,
   model=match_model, cache_dir=cache_dir)`, passing `call=call` only
   when `call` is not `None`; then `pairs = claim-matcher
   find_contradictions(matched, current, model=match_model,
   cache_dir=cache_dir)` (again passing `call` only when given); then
   `detection = discrepancy-detector detect(matched, current, now=now,
   contradictions=pairs)`. The ledger files keep the
   observations as recorded; matching is redone on every build.
5. `append(ledger_dir, [], [], detection.new_events)`; the ledger used
   from here on is `matched` with `detection.new_events` added to the
   end of its events.
6. `ledger-modeler model_ledger(that ledger, detection,
   reserved=reserved)` gives `model` and `batches`.

`runs_added` and `observations_added` count the runs and observations
of step 2 whose ids were neither in `before` nor earlier in step 2.
`open`, `accepted` and `resolved` count `detection.discrepancies` by
status; `open_by_kind` counts the open ones per `kind`, with keys in
sorted order and only kinds that occur. With no extractions, steps 2
and 3 write nothing new and detection still runs over the ledger as it
is. `LedgerError` is not caught.
