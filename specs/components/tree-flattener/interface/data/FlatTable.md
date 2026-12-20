# `FlatTable`

```json
{"name": "orders.items",
 "columns": ["orders.items_id", "orders_id", "sku"],
 "rows": [["1", "7", "A1"]],
 "pointers": [["/data/0/items/0", "/data/0", "/data/0/items/0/sku"]]}
```

`rows` and `pointers` have one entry per row, each with exactly
`len(columns)` items. A cell is a `str` or `None`; its pointer is the
JSON pointer of the value it came from, and `None` exactly when the cell
is `None`.
