# `ExtractResult`

```json
{"facts": [Fact, ...], "rejected": [Rejection, ...]}
```

# `Rejection`

```json
{"source_id": "sources/q1.mbox", "chunk_index": 0, "reason": "span_not_found",
 "item": {"kind": "entity", "entity_type": "decision", "entity_name": "...", "quote": "..."}}
```

`reason` is one of `span_not_found`, `invalid_fact`, `low_confidence`,
`duplicate`. `item` is the model's item as it returned it.
