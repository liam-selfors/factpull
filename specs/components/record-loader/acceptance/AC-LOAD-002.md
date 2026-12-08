# AC-LOAD-002

Covers: R-LOAD-002
Kind: generated-test

```gherkin
Given a DuckDB file in a temporary directory with table main.customers (customer_id INTEGER, email VARCHAR)
  holding one old row (9, 'old@x.io')
  and a RowBatch for "customers" with columns ["customer_id", "email"], types ["integer", "string(16)"],
  rows [["1", "a@x.io"], ["2", None]] and one ProvenanceRow for customer 1's email
When load("duckdb", path, "", "main", [batch]) is called
Then it returns {"customers": 2, "factpull_provenance": 1},
  main.customers holds exactly (1, 'a@x.io') and (2, NULL),
  and main.factpull_provenance holds one row with entity "customers", entity_key "1",
  field "email" and confidence 1.0
```
