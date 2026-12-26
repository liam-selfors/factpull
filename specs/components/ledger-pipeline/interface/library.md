# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `ledger_pipeline.py`.

```
record_and_detect(extractions: list[dict], current: dict[str, str], *, ledger_dir: str, model_name: str | None,
                  now: str, reserved: list[str] = (), match_model: str | None = None, call=None,
                  cache_dir: str | None = None, participants: list[dict] = (), entities: list[dict] = (),
                  tables: list[dict] = (), said: dict | None = None, correct=None,
                  repo_root: str = ".") -> LedgerBuild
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
`claim-identity`, `claim-matcher`, `discrepancy-detector`,
`ledger-modeler`, `party-resolver` and `cross-checker` are reached through
dependency loading with `repo_root` (from `<repo_root>/gen/<slug>/` when
it exists, else from the tool root, the parent of the `gen` directory
holding `ledger_pipeline.py`).

`LEDGER_TABLES` is `ledger-modeler`'s `FIXED` followed by
`party-resolver`'s `FIXED`, written out as a literal tuple equal to
them, so callers can keep their own table names clear of the ledger's.
`said` maps source ids to message ids to `[time, precision]` or
`[time, precision, speaker]`, as `discrepancy-detector` states, with
`speaker` a participant id (a message's sender) or `None`. Every
`detect` call is given `<said by party>`: `said` with each entry's
third element, when it has one, replaced by the `party_id` of the
party in `party.parties` that has a `participant` member whose
`member_ref` equals it, else `None`. So the same person writing from
two addresses that party resolution joins is one speaker, and a
document's or recording's own participant is none. Every `detect`
call is also given `names=<{party_id: name} for each party in
party.parties>`, so checks name people as party resolution does.
`participants`, `entities` and `tables` are passed to `party-resolver`
and `cross-checker` in the forms they state.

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
3a. Claim IDs: `ids = claim-identity assign(ledger, ledger_dir)`; then
   `ledger` is replaced by a `fact-ledger` `Ledger` with the same `runs`
   and `events` and, per observation in order, a new dict holding every
   key of the observation, with `claim_key` replaced by
   `ids.keys[ids.ids[<its observation_id>]]` (the key of its ID's first
   claim) and `claim_id` added as `ids.ids[<its observation_id>]`. So a
   claim keeps its key, and its discrepancies their ids, when a later
   pass or run names it differently. `RegistryError` is not caught.
3b. Corrections, only when `correct` is not `None`: `applied =
   correct(ledger)`, an object with attributes `runs`, `observations`,
   `statuses`, `notes` and `disputes` (`conversation-pipeline` passes
   `correction-ledger`'s `apply` over the ledger directory's
   corrections); `ledger` is replaced by a
   `fact-ledger` `Ledger` with `applied.runs`, `applied.observations` and
   the same `events`. So every later step sees the corrected statements;
   the ledger files keep them as stated.
4. `matched = claim-matcher canonicalize(ledger, current,
   model=match_model, cache_dir=cache_dir, vetoes=vetoes)` with `vetoes`
   a new empty list, passing `call=call` only when `call` is not `None`.
   Then group names: `groups = claim-identity name_groups(<members>,
   ledger_dir, now=now)`, where `<members>` is the partition of the
   `claim_id`s of `matched`'s observations into *connected* sets: two IDs
   are in one set when some `claim_key` has observations of both,
   directly or through other IDs (an ID whose observations carry two
   keys joins both keys' IDs). Each set lists its IDs in ledger order of
   first observation, and the sets come in that order of their first ID.
   So one claim ID never has two group names; `matched` is replaced by a
   `fact-ledger` `Ledger` with the same `runs` and `events` and, per
   observation in order, a new dict holding every key of it plus
   `group_id` (`groups[<its claim_id>]`, or `None` when it has no
   `claim_id`). Then `pairs = claim-matcher
   find_contradictions(matched, current, model=match_model,
   cache_dir=cache_dir)` and `judgments = claim-matcher
   judge_values(matched, current, model=match_model,
   cache_dir=cache_dir)` (again passing `call` only when given); then
   `party = party-resolver resolve_parties(participants, entities,
   tables, model=match_model, cache_dir=cache_dir,
   reserved=<reserved followed by ledger-modeler's FIXED>)` (passing
   `call` only when given); then `detection = discrepancy-detector
   detect(matched, current, now=now, contradictions=pairs,
   judgments=judgments, said=<said by party>, names=<names>,
   closing_notes=<applied.notes>, disputes=<applied.disputes>)` (`{}` and
   `[]` without `correct`). The ledger files keep the
   observations as recorded; matching is redone on every build.
4a. `findings = cross-checker find_cross_source(detection.claims, tables,
   party.parties, model=match_model, cache_dir=cache_dir,
   quotes=<for each claim key of matched observations whose run's
   content_hash equals current[source], the evidence quote of the first
   such observation in ledger order>)` (passing
   `call` only when given). When `findings` is not empty, `detection`
   is replaced by `detect(matched, current, now=now,
   contradictions=pairs, cross_source=findings, judgments=judgments,
   said=<said by party>, names=<names>, closing_notes=<applied.notes>,
   disputes=<applied.disputes>)`.
5. `append(ledger_dir, [], [], detection.new_events)`; the ledger used
   from here on is `matched` with `detection.new_events` added to the
   end of its events.
6. `ledger-modeler model_ledger(that ledger, detection,
   reserved=reserved, joins=ids.joins, vetoes=vetoes)` gives `model` and `batches`; the party model's
   entity types and relationships are appended to that model, and its
   batches to `batches`. `parties` is the number of `party.parties`.

`runs_added` and `observations_added` count the runs and observations
of step 2 whose ids were neither in `before` nor earlier in step 2.
`open`, `accepted` and `resolved` count `detection.discrepancies` by
status; `open_by_kind` counts the open ones per `kind`, with keys in
sorted order and only kinds that occur. With no extractions, steps 2
and 3 write nothing new and detection still runs over the ledger as it
is. `LedgerError` is not caught.
