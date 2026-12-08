# AC-LOAD-003

Covers: R-LOAD-003
Kind: generated-test

```gherkin
Given the DuckDB file of AC-LOAD-002 after that load, and two batches: one for "customers"
  with rows [["3", "c@x.io"]] and one for "orders" (a table that does not exist) with
  columns ["order_id"], types ["integer"] and rows [["1"]]
When load("duckdb", path, "", "main", batches) is called
Then it raises LoadError, and main.customers still holds exactly (1, 'a@x.io') and (2, NULL),
  and main.factpull_provenance still holds one row
```
