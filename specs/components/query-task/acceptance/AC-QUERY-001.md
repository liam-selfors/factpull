# AC-QUERY-001

Covers: R-QUERY-001
Kind: generated-test

```gherkin
Given a workspace whose factpull.toml sets output.duckdb_path to a file in which the test created
  main.customers (customer_id INTEGER, name VARCHAR) with rows (1, 'Ada'), (2, NULL), (3, 'Cy')
When main(["query", "select count(*) as n from customers", "--workspace", w]) is called
Then it returns 0 and stdout is "n\n3\n"

When main(["query", "select * from customers order by 1", "--workspace", w, "--no-header"]) is called
Then stdout is "1\tAda\n2\t\n3\tCy\n"

When main(["query", "select * from nope", "--workspace", w]) is called
Then it returns 1 and stderr starts with "factpull: "
```
