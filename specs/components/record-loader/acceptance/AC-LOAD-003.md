# AC-LOAD-003

Covers: R-LOAD-003
Kind: generated-test

```gherkin
Given a DuckDB file in a temporary directory with table main.customers (customer_id INTEGER, email VARCHAR)
  holding one row (1, 'a@x.io'), and table main.factpull_provenance with the interface's
  seven columns holding one row with entity "customers"
  and two batches: one for "customers" with columns ["customer_id", "email"],
  types ["integer", "string(16)"] and rows [["3", "c@x.io"]], and one for "orders"
  (a table that does not exist) with columns ["order_id"], types ["integer"] and rows [["1"]]
When load("duckdb", path, "", "main", batches) is called
Then it raises LoadError, main.customers still holds exactly (1, 'a@x.io'),
  and main.factpull_provenance still holds exactly one row
```
