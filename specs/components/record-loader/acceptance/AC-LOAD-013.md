# AC-LOAD-013

Covers: R-LOAD-008
Kind: generated-test

```gherkin
Given DuckDB files prev.duckdb and next.duckdb in tmp_path, each with a table main.dmt_audit
  (invocation_id VARCHAR PRIMARY KEY, status VARCHAR, started_at TIMESTAMPTZ, manifest_json VARCHAR),
  prev holding ('a', 'success', 2026-01-01T00:00:00Z, '{}') and ('b', 'success', 2026-01-02T00:00:00Z, '{}'),
  and next holding ('c', 'success', 2026-01-03T00:00:00Z, '{}')
When carry_audit(<prev>, <next>) is called
Then it returns 2, next's dmt_audit holds exactly a, b and c, and prev still holds exactly a and b
When it is called again
Then it returns 0 and next's dmt_audit still holds exactly a, b and c

Given prev's dmt_audit has an extra column note VARCHAR and next's has an extra column steps_total INTEGER,
  with prev holding ('a', 'success', 2026-01-01T00:00:00Z, '{}', 'x') and next empty
When carry_audit(<prev>, <next>) is called
Then it returns 1 and next's row a has status 'success' and steps_total null

Given a prev.duckdb with no dmt_audit table, or no prev.duckdb at all, or a next.duckdb with no dmt_audit table
When carry_audit(<prev>, <next>) is called
Then it returns 0 and next.duckdb is unchanged

Given prev.duckdb is a file of 16 bytes of text that is not a DuckDB database and next.duckdb has a dmt_audit table
When carry_audit(<prev>, <next>) is called
Then it raises LoadError and next's dmt_audit is unchanged
```
