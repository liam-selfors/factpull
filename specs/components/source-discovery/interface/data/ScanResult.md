# `ScanResult`

```json
{"new": ["sources/memo.md"], "changed": ["sources/orders.csv"],
 "unchanged": ["sources/customers.csv"], "removed": ["sources/old.csv"]}
```

Each list holds source ids, sorted. Every source passed to `compare` is in
exactly one of `new`, `changed`, `unchanged`; `removed` lists ids in the
state file that are not among the sources.
