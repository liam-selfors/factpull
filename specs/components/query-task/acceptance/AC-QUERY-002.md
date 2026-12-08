# AC-QUERY-002

Covers: R-QUERY-001
Kind: generated-test

```gherkin
Given a workspace whose configured duckdb_path does not exist
When main(["query", "select 1", "--workspace", w]) is called
Then it returns 1 and stderr contains "run factpull build first"

Given a workspace whose factpull.toml sets output.target "postgres" and postgres_url "postgresql://db/x"
When main(["query", "select 1", "--workspace", w]) is called
Then it returns 3 and stderr contains "only the duckdb target"
```
