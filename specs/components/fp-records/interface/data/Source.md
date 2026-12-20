# `Source`

```json
{"source_id": "sources/customers.csv", "kind": "table",
 "path": "/work/acme/sources/customers.csv", "content_hash": "9f86d0...",
 "media_type": "text/csv", "meta": {}}
```

`kind` is one of `table`, `tree`, `log`, `text`, `audio`. `path` is absolute for a
file and `null` for a database table. `content_hash` is 64 lowercase hex
characters.
