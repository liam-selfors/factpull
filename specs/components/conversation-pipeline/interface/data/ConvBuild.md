# `ConvBuild`

```json
{"model": LogicalModel, "batches": [RowBatch, ...], "sources": 2, "conversations": 5,
 "messages": 61, "facts": 34, "rejected": 3, "rejected_by_reason": {"low_confidence": 2, "span_not_found": 1}, "skipped": [["sources/x.zip", "sources/x.zip: not a Slack export"]], "ledger": null}
```

`ledger` is the `ledger-pipeline` `LedgerBuild` when `ledger_dir` was
given, else `null`.
