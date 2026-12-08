# `TableProfile`, `ColumnProfile`

```json
{"name": "orders", "source_id": "sources/orders.csv", "row_count": 2,
 "columns": [
   {"name": "order_id", "source_name": "Order ID", "type": "integer",
    "nullable": false, "null_count": 0, "distinct_count": 2, "max_length": 2,
    "unique": true}],
 "primary_key": ["order_id"]}
```

`unique` is true when the column is a key candidate.
