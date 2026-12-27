# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `ledger_modeler.py`.

```
model_ledger(ledger, detection, *, reserved: list[str] = (), joins: list[dict] = (), vetoes: list[dict] = (),
             repo_root: str = ".") -> tuple[LogicalModel, list[RowBatch]]
FIXED = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
         "discrepancy_observation", "audit_event", "open_discrepancy", "claim_join", "claim_veto")
```

`ledger` is read through its attributes `runs`, `observations` and
`events`, lists of dicts in the record forms of `fact-ledger` (a run's
`run_id`, `kind`, `source_id`, `content_hash`, `model`,
`prompt_version`, `pass_no`, `output_digest`, `started_at`; an
observation's `observation_id`, `run_id`, `claim_key`, `fact`,
`message_id` and, when present, `claim_id`, where `fact` is an
`fp-records` `to_dict` fact dict; an
event's `event_id`, `at`, `discrepancy_id`, `action`, `actor`, `note`,
`value`, `fingerprint`). `detection` is read through its attributes
`claims`, `values` and `discrepancies`, objects read through their
attributes as `discrepancy-detector` names them (a claim's `claim_key`,
`kind`, `entity_type`, `entity_name`, `subject`, `target_name`,
`current_value`, `support`, `runs`, `first_seen`, `last_seen`; a value's
`claim_key`, `value`, `observations`, `first_seen`, `last_seen`; a
discrepancy's `discrepancy_id`, `kind`, `claim_key`, `status`, `values`,
`observation_ids`, `source_ids`, `suggested_check`, `opened_at`).
`joins` are `claim-identity` registry records (`observation_id`,
`claim_id`, `claim_key`, `rule`, `matched`). `vetoes` are `claim-matcher`
veto dicts (`rule`, `claim_key`, `other_claim_key`, `confidence`). An
observation may also hold `group_id`.
`LogicalModel`, `EntityType`, `Field` and `Relationship` are
`fp-records`'; `RowBatch` is `record-loader`'s. Both are reached
through dependency loading with `repo_root` (from
`<repo_root>/gen/<slug>/` when it exists, else from the tool root, the
parent of the `gen` directory holding `ledger_modeler.py`).

## Names

Each name of `FIXED`, in order, is used as is unless it is in `reserved`
or already used, in which case `_2`, `_3`, … is appended (the first
free one). Every later mention of a table (relationships, `RowBatch`
entity) uses its final name.

## Tables

Entity types, in `FIXED` order, each with `description` `None`,
`source_ids` the sorted distinct `source_id`s of the ledger's runs, and
fields `nullable` false unless marked `null`:

1. `extraction_run`: `run_id string` (key), `kind string`, `source_id
   string`, `content_hash string`, `model_name string`, `prompt_version
   string`, `pass_no bigint`, `output_digest string`, `started_at
   timestamp_tz`.
2. `observation`: `observation_id string` (key), `run_id string`,
   `claim_key string`, `source_id string`, `message_id string` null,
   `kind string`, `entity_type string`, `entity_name string`, `attribute
   string` null, `value string` null, `relation string` null,
   `target_type string` null, `target_name string` null, `quote string`,
   `location string`, `confidence decimal(4,3)`, `claim_id string` null,
   `stated_value string` null, `correction_id string` null, `entered_by
   string` null.
3. `claim`: `claim_key string` (key), `kind string`, `entity_type
   string`, `entity_name string`, `subject string` null, `target_name
   string` null, `current_value string` null, `support bigint`, `runs
   bigint`, `first_seen timestamp_tz`, `last_seen timestamp_tz`,
   `claim_id string` null, `group_id string` null, `entered bigint`.
4. `claim_value`: `claim_key string`, `value string` (key: both),
   `observations bigint`, `first_seen timestamp_tz`, `last_seen
   timestamp_tz`.
5. `discrepancy`: `discrepancy_id string` (key), `kind string`
   (`accepted_values` `["unstable", "value_conflict", "superseded",
   "low_support", "dropped", "contradiction", "cross_source",
   "correction_conflict"]`), `claim_key string`, `status string`
   (`accepted_values` `["open", "accepted", "resolved"]`),
   `observed_values string`, `source_ids string`, `suggested_check
   string`, `opened_at timestamp_tz` null.
6. `discrepancy_observation`: `discrepancy_id string`, `observation_id
   string` (key: both).
7. `audit_event`: `event_id string` (key), `occurred_at timestamp_tz`,
   `discrepancy_id string`, `action string`, `actor string`, `note
   string` null, `value string` null, `fingerprint string` null.
8. `open_discrepancy`: `discrepancy_id string` (key), `kind string`,
   `entity_type string`, `entity_name string`, `subject string` null,
   `target_name string` null, `current_value string` null,
   `observed_values string`, `support bigint`, `runs bigint`,
   `suggested_check string`, `evidence string`, `opened_at timestamp_tz`
   null.
9. `claim_join`: `observation_id string` (key), `matched_observation_id
   string`, `claim_id string`, `claim_key string`, `wording string`,
   `matched_wording string`, `quote string`, `matched_quote string`.
10. `claim_veto`: `claim_key string`, `other_claim_key string` (key:
   both), `rule string` (`accepted_values` `["cooccur", "kind",
   "quote"]`), `confidence double`.

Every field without `accepted_values` has none. Relationships, in this
order, none nullable, each named `<from table>_<from field>` and
pointing at the key field of the table named: `observation_run_id`
(to `extraction_run`), `claim_value_claim_key` and
`discrepancy_claim_key` (to `claim`),
`discrepancy_observation_discrepancy_id` (to `discrepancy`),
`discrepancy_observation_observation_id` (to `observation`) and
`open_discrepancy_discrepancy_id` (to `discrepancy`),
`claim_join_observation_id` and `claim_join_matched_observation_id`
(to `observation`). `audit_event` has
no relationship: it keeps events of discrepancies that are no longer
detected.

## Rows

All cells are text or `None`; numbers are written with `str`.

- `extraction_run`: one row per ledger run, in order; `model_name` is
  the run's `model`.
- `observation`: one row per ledger observation, in order. `source_id`,
  `quote` and `confidence` come from the fact's `evidence`; `location`
  is `chars <start>-<end>` from `evidence.location`, or `entered by <entered_by>` when it has no location; `value` is `None`
  when the fact's value is `None`, `true`/`false` for a boolean, else
  `str(value)`; `claim_id`, `stated_value` (written like `value`),
  `correction_id` and `entered_by` are the observation's (`None` when it
  has none): a corrected statement shows the value as stated beside the
  corrected one, and a fact a person entered says who; the other fact
  fields are copied.
- `claim`: one row per detection claim, in order; `claim_id` and
  `group_id` are those of the first observation in ledger order with the
  claim's `claim_key` (`None` when there is none or it has no such
  field). `group_id` is the claim's durable name. `entered` is the
  claim's `entered` (0 when it has none), so a support count that
  includes facts a person entered says how many.
- `claim_value`: for each detection claim in order, its rows. An
  `attribute` claim has one row per detection value with its
  `claim_key`, in order. An `entity` or `relationship` claim has one row
  per *wording*: the observations with its `claim_key` grouped by
  `normalize(entity_name)` (`str.casefold`, each run of whitespace made
  one space, stripped), in order of first observation; `value` is the
  `entity_name` of the group's first observation, `observations` the
  group's size, `first_seen`/`last_seen` the earliest and latest
  `started_at` of its observations' runs. A claim without observations
  has none. So a claim joined from different wordings keeps each one.
- `claim_veto`: one row per veto, in order, keeping the first of any
  with the same `claim_key` and `other_claim_key`: two facts the model
  grouped that the data kept apart, and the rule that did.
- `claim_join`: one row per record of `joins` whose `rule` is `match`
  and whose `observation_id` and `matched` are both ledger
  observations, in order; `matched_observation_id` is `matched`;
  `wording` and `quote` are the observation's fact's `entity_name` and
  evidence `quote`, `matched_wording` and `matched_quote` those of the
  matched observation.
- `discrepancy`: one row per detection discrepancy, in order;
  `observed_values` is its `values` joined by ` / `, `source_ids`
  joined by `, `.
- `discrepancy_observation`: for each discrepancy in order, one row per
  observation id, in order.
- `audit_event`: one row per ledger event, in order; `occurred_at` is
  the event's `at`.
- `open_discrepancy`: one row per discrepancy whose status is `open`, in
  order: `discrepancy_id`, `kind`, `suggested_check` and `opened_at` are
  the discrepancy's (so `kind` is the discrepancy kind, never the
  claim's own `kind`); `entity_type`, `entity_name`, `subject`,
  `target_name`, `current_value`, `support` and `runs` are those of the
  claim whose `claim_key` equals the discrepancy's; `observed_values` is
  as above; and `evidence` one line per observation id, in order, joined by
  `\n`: `<source_id> [<where>]: "<quote>"`, where `<where>` is
  `message <message_id>` when the observation has a `message_id`, else
  its `location`.

Every batch has the table's field names as `columns`, their types as
`types`, and no provenance rows. The batches are returned in table
order.
