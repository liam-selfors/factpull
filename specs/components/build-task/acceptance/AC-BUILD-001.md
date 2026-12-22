# AC-BUILD-001

Covers: R-BUILD-001
Kind: generated-test

```gherkin
Given a workspace whose sources folder holds customers.csv
  ("customer_id,city\n1,Oslo\n2,Rome\n"), orders.csv ("order_id,customer_id\n10,1\n11,2\n")
  and memo.md, a fake dmt that logs its arguments, and a DuckDB file at the configured
  duckdb_path in which the test has created main.customers (customer_id INTEGER, city VARCHAR)
  and main.orders (order_id INTEGER, customer_id INTEGER)
When main(["build", "--workspace", w]) is called
Then it returns 0, the dmt log holds exactly "compile", "plan", "apply", "test" in that order,
  model/models/factpull.yml exists and declares entities customers and orders with a foreign key
  on orders referencing ref('customers'), main.customers holds 2 rows, main.orders holds 2 rows,
  and <w>/.factpull/state.json has keys "sources/customers.csv", "sources/memo.md" and "sources/orders.csv"
```
