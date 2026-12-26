# `LedgerBuild`

```json
{"model": LogicalModel, "batches": [RowBatch, ...], "runs_added": 4, "observations_added": 152,
 "open": 9, "accepted": 2, "resolved": 1, "open_by_kind": {"low_support": 2, "unstable": 6, "value_conflict": 1}, "parties": 41,
 "fact_claims": [["attribute|project|alpha|cost"]], "current": {"attribute|project|alpha|cost": ["2000", null]},
 "corrections": [], "fact_corrections": [[null]]}
```

`model` is the `ledger-modeler` model followed by the `party-resolver`
model, `batches` their row batches, and `parties` the number of parties.

`fact_claims` (default an empty list) has, for each extraction in
order, a list with, for each of its `facts` pairs in order, the
`claim_key` of that pair's observation (by its `observation_id`) in the
matched ledger of step 4. `current` (default an empty dict) maps the
`claim_key` of each claim of kind `attribute` in `detection.claims`
that is not dropped to `[current_value, resolution]`: `resolution` is
`{"actor", "at", "note"}` of the latest `resolved` event, in the ledger
used from step 5 on, whose `discrepancy_id` is `discrepancy-detector`
`discrepancy_id(kind, claim_key)` for a `kind` in its `VALUE_KINDS`
(a value resolved on a `superseded` or `low_support` item counts as on
a `value_conflict`), when there is one and its `value` equals
`current_value`; else `None`.

`corrections` (default an empty list) is `applied.statuses` from step
3b (empty without `correct`): one `correction-ledger` status row per correction of a statement or
of a missing fact, so the build can show what each correction did.

`fact_corrections` (default an empty list) is parallel to `fact_claims`:
per pair `None`, or, when its observation after step 3b has a
`correction_id`, `{"correction_id", "actor", "at", "value"}` (`actor` and
`corrected_at` of that id's row of `applied.statuses`, and the fact's
`value`).
