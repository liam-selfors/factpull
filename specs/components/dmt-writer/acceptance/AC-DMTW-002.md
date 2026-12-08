# AC-DMTW-002

Covers: R-DMTW-002
Kind: generated-test

```gherkin
Given target "duckdb", duckdb_path "/w/factpull.duckdb" and postgres_url ""
When profile_document is called
Then it returns {"factpull": {"target": "dev", "outputs": {"dev":
  {"type": "duckdb", "path": "/w/factpull.duckdb", "schema": "main"}}}}

Given target "postgres" and postgres_url built in the test as
  "postgresql://app:" + "hunter2" + "@db.internal/crm"
When profile_document is called
Then outputs.dev is {"type": "postgres", "host": "db.internal", "port": 5432, "user": "app",
  "password": "{{ env_var('FACTPULL_PG_PASSWORD', '') }}", "dbname": "crm", "schema": "public"}
  and "hunter2" appears nowhere in str(result)
```
