# `ConvBuild`

```json
{"model": LogicalModel, "batches": [RowBatch, ...], "sources": 2, "conversations": 5,
 "messages": 61, "facts": 34, "rejected": 3, "rejected_by_reason": {"low_confidence": 2, "span_not_found": 1}, "skipped": [["sources/x.zip", "sources/x.zip: not a Slack export"]], "ledger": null,
 "replaced": [["sources/c.zip", 1, "general/2023-11-14.json message 2"]]}
```

`replaced` lists, in source order, the sources whose text step 1a
cleaned, as `[source_id, count, location]`; it defaults to an empty list.

`ledger` is the `ledger-pipeline` `LedgerBuild` when `ledger_dir` was
given, else `null`.
