# `RowBatch`, `ProvenanceRow`

```json
{"entity": "customers", "columns": ["customer_id", "email"],
 "types": ["integer", "string(16)"],
 "rows": [["1", "a@x.io"], ["2", null]],
 "provenance": [{"entity": "customers", "entity_key": "1", "field": "email",
                 "source_id": "sources/customers.csv", "location": "row 1, column Email",
                 "quote": "a@x.io", "confidence": 1.0}]}
```

`types[i]` is the logical type of `columns[i]`; every row has
`len(columns)` cells. `provenance` may be a `list` or any iterable that
can be iterated once, such as a generator, so a caller need not hold one
`ProvenanceRow` per cell in memory.
