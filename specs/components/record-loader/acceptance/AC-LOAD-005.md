# AC-LOAD-005

Covers: R-LOAD-002
Kind: generated-test

```gherkin
Given a DuckDB file with tables main.a (id INTEGER) and main.b (id INTEGER, flag BOOLEAN) and no
  factpull_provenance table, and two RowBatches in this order: "a" with rows [["1"], ["2"], ["3"]]
  and two ProvenanceRows, and "b" with columns ["id", "flag"], types ["integer", "boolean"],
  rows [] and no provenance
When load("duckdb", path, "", "main", batches) is called
Then it returns {"a": 3, "b": 0, "factpull_provenance": 2},
  main.factpull_provenance exists with columns, in order, entity, entity_key, field, source_id,
  location, quote, confidence, and holds 2 rows

When load is called again with only batch "a" holding rows [["9"]] and one ProvenanceRow
Then main.a holds exactly (9) and main.factpull_provenance holds exactly 1 row
```
