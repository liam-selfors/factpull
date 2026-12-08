# `Fact`

```json
{"kind": "attribute", "entity_type": "person", "entity_name": "Jane Doe",
 "attribute": "job_title", "value": "CFO", "value_type": "string",
 "target_type": null, "target_name": null, "relation": null,
 "evidence": {"source_id": "sources/memo.md", "location": {...}, "quote": "Jane Doe as CFO", "confidence": 0.9}}
```

`kind` is one of:

- `entity`: an entity of `entity_type` named `entity_name` exists;
  `attribute`, `value`, `value_type`, `target_*` and `relation` are `null`.
- `attribute`: the entity has `attribute` (lower snake_case) equal to
  `value` (a JSON scalar); `value_type` is one of `string`, `integer`,
  `decimal`, `boolean`, `date`, `timestamp`, `amount`, `quantity`.
- `relationship`: the entity is related by `relation` (lower snake_case)
  to the entity of `target_type` named `target_name`; `attribute`,
  `value` and `value_type` are `null`.
