# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `discrepancy_detector.py`.

```
detect(ledger, current: dict[str, str], *, now: str, contradictions: list = (), cross_source: list = (),
       repo_root: str = ".") -> Detection
discrepancy_id(kind: str, claim_key: str) -> str
KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source")
```

`ledger` is a `fact-ledger` `Ledger`; `normalize` and `claim_key` are
`fact-ledger`'s, reached through dependency loading with `repo_root`
(from `<repo_root>/gen/fact-ledger/` when it exists, else from the tool
root, the parent of the `gen` directory holding
`discrepancy_detector.py`). An observation's `fact` is a dict in the `fp-records` `to_dict` form;
its `evidence` is `{"source_id", "location", "quote", "confidence"}`,
of which the detector reads only `quote` and `confidence`. An
observation's source id is its run's `source_id`. `current` maps each source id now in the
workspace to its content hash. `now` is a UTC time `YYYY-MM-DDTHH:MM:SSZ`.
`Detection`, `Claim`, `ClaimValue`, `Discrepancy` are dataclasses
(`eq=True`) with these fields, in order:

- `Detection`: `claims`, `values`, `discrepancies`, `new_events` (lists).
- `Claim`: `claim_key`, `kind`, `entity_type`, `entity_name`, `subject`
  (the attribute or relation, else `None`), `target_name`,
  `current_value`, `support`, `runs`, `first_seen`, `last_seen`.
- `ClaimValue`: `claim_key`, `value`, `observations`, `first_seen`,
  `last_seen`.
- `Discrepancy`: `discrepancy_id`, `kind`, `claim_key`, `status`,
  `values`, `observation_ids`, `source_ids`, `suggested_check`,
  `opened_at`.

## Active observations

A run is active when `current[run.source_id] == run.content_hash` and
its `(model, prompt_version)` equals that of the active-hash run of the
same source with the latest `started_at` (ties: later in the ledger).
An observation is active when its run is active. An observation's
subject entity claim key is its `entity_key` when it has one (as
`claim-matcher` adds), else `claim_key` of the entity fact
`{"kind": "entity", "entity_type": <its entity_type>, "entity_name":
<its entity_name>}`; its target entity claim key, for a relationship,
is its `target_key` when it has one, else `claim_key` of the entity
fact for its `target_type` and `target_name`. A claim's subject and
target entities are those of its first active observation. A claim's group runs
are the active runs of the source(s) of its active observations.

## Claims and values

One `Claim` per `claim_key` of an active observation, in order of first
active observation: `kind`, `entity_type`, `entity_name` (first
spelling), `subject`, `target_name` from that observation's fact;
`support` the number of distinct active runs that observed it; `runs` the
number of its group runs; `first_seen`/`last_seen` the earliest and
latest `started_at` of the runs of all its observations, active or not.
A value is `normalize(str(value))` for an attribute (booleans as
`true`/`false`) and `"true"` otherwise. `values` has one `ClaimValue`
per (claim, value) over all observations of the claimed keys, active or
not, in order of first observation, counting observations. The
`current_value` is the `value` of the latest `resolved` event for the
`value_conflict` of that claim when that discrepancy's status (see
"Status and audit events") is `resolved`; otherwise, including after it
is reopened, the value with most active observations, ties going to the
smallest value (Python string order), so the choice does not depend on
the order observations were recorded in.

## Dropped claims

A source of `current` that has active runs may have a previous version:
among its runs whose `content_hash` differs from `current[source]`, the
one with the latest `started_at` (ties: later in the ledger) names it;
the previous runs are the runs with that content hash and that run's
`(model, prompt_version)`. A claim key that every previous run of a
source observed, and that no active observation has, is a dropped
claim. Dropped claims follow the other claims, in order of first
previous observation. Each is a `Claim` with its fields from that
observation's fact, `support` 0, `runs` the number of active runs of
the source, `first_seen`/`last_seen` as for other claims, and
`current_value` the value with most previous observations (ties: the
smallest).

## Discrepancies

In claim order, each claim that is not dropped gives, in this order:

- `unstable` when its group runs are at least 2 and `0 < support <
  runs` (the unstable condition), unless it is an attribute or
  relationship claim whose subject entity, or (for a relationship) whose
  target entity, has an entity claim that meets the unstable condition:
  such a claim only echoes its entity's instability.
- `value_conflict` when it is an attribute claim with at least two
  distinct values among its active observations.
- `superseded` when it is a relationship claim with subject `supersedes`.
- `low_support` when it does not meet the unstable condition, has exactly one active
  observation, and that observation's confidence is below `0.7`.

Each dropped claim gives `dropped`, unless it is an attribute or
relationship claim whose subject or target entity has a dropped entity
claim. For `dropped`, `values` are the distinct values of its previous
observations, sorted, `observation_ids` those observations' ids in
ledger order, and `<q>` and `<s>` below come from the first of them.

Then the pairs of `contradictions`, each a pair of claim keys `[a, b]`,
are filtered. A pair is valid when both are claims of this detection
and they differ. A valid pair is dropped when one side's claim has an
active observation whose subject entity claim key is the other side's
subject entity claim key (matching already made them one claim, and any
disagreement shows as a `value_conflict`). The rest are grouped by the
unordered pair of their two subject entity claim keys; each group keeps
one pair: the one with the most `attribute` sides, ties going to the
one given first, and a pair given before in either order counts once.
Each kept pair, in the order given, gives one `contradiction`: with `first` and `second` the two in claim order,
`claim_key` is `first`, `discrepancy_id` is
`discrepancy_id("contradiction", first + "||" + second)`, `values` are
the two claims' labels, sorted, `observation_ids` both claims' active
observations' ids in ledger order, and `source_ids` their sorted
distinct sources. A claim's label is `<entity_type> "<entity_name>"`,
followed for an attribute by `: <subject> = <current_value>` and for a
relationship by ` <subject> "<target_name>"`.

Last, each finding of `cross_source` (a `cross-checker` finding dict
`{"claim_key", "source_id", "entity", "row", "column", "value",
"confidence"}`), in order, whose `claim_key` is a claim of this
detection, gives one `cross_source` discrepancy, skipping one whose id
was already given, and skipping an `entity` claim's finding when an
`attribute` claim with the same subject entity claim key has a finding
for the same `source_id`, `entity` and `row` (the attribute says the
same with its value): `claim_key` its claim key, `discrepancy_id`
`discrepancy_id("cross_source", claim_key + "||" + source_id + "#" +
entity + ":" + str(row))`, `values` the sorted pair of the claim's
label and `<entity> row <row>: <column> = <value>`, `observation_ids`
the claim's active observations' ids in ledger order, and `source_ids`
the sorted distinct sources of those observations and the finding's
`source_id`.

`discrepancy_id(kind, claim_key)` is the first 16 hex characters of
the SHA-256 of `kind + "|" + claim_key`. `values` are the distinct
active values, sorted; `observation_ids` the active observations' ids in
ledger order; `source_ids` their sorted distinct source ids. The
fingerprint is `"|".join(values)`. `suggested_check`, with `<q>` the
first active observation's quote and `<s>` its source id:

- `unstable`: `Seen in <support> of <runs> passes. Re-read "<q>" in <s> and confirm or reject: <entity_type> "<entity_name>".`
- `value_conflict`: `Values differ: <values joined by " / ">. Check the quoted evidence and resolve to one value.`
- `superseded`: `"<entity_name>" replaces "<target_name>". Confirm the earlier decision no longer holds.`
- `low_support`: `One weak sighting (confidence <c>). Confirm "<q>" in <s>.`
- `dropped`: `Seen in every pass of the previous version of <s> but in none of the current one. Check whether "<q>" was removed or missed.`
- `contradiction`: `These claims disagree: <first's label> / <second's label>. Check which one holds now.`
- `cross_source`: `The conversations say <label>; <table source> row <row> has <column> = "<value>". Check which is right and correct the other.`

## Status and audit events

The last ledger event of a discrepancy id decides its state. Each
detected discrepancy:

- with no event: a new event `opened` (for `superseded`, `accepted`)
  with actor `rule:detector`; status `open` (`accepted`).
- whose last event is `closed`: a new `reopened` event; status `open`.
- whose last event is `resolved` or `accepted` with a fingerprint that
  is not `null` and differs from the current one: a new `reopened`
  event; status `open`. Otherwise the status is that action.
- otherwise: status `open`, no new event.

`opened_at` is the `at` of its latest `opened` or `reopened` event (a
new one included). A discrepancy id whose last event is `opened` or
`reopened` and that is not detected now gets a `closed` event, note
`no longer observed`. New events have `at` `now`, the current
fingerprint (for `closed`, `null`), `note` and `value` `null` unless
stated, and `event_id` the first 16 hex characters of the SHA-256 of
`discrepancy_id + "|" + action + "|" + now`; they are returned in the
order made, closings last.
