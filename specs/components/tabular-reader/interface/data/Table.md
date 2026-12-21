# `Table`

```json
{"name": "customers", "columns": ["customer_id", "name", "email"],
 "rows": [["1", "Ada", "ada@example.com"], ["2", "Bob", null]]}
```

`name` is the file name without its extension for delimited text, and
`<file stem>.<sheet name>` for Excel. Every row has exactly
`len(columns)` cells; each cell is a `str` or `None`. `lines` (not in
the JSON above, and not compared by `==`) has one entry per row: the
row's 1-based line in a delimited file, or its row number in a worksheet.
