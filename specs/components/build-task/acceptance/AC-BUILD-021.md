# AC-BUILD-021

Covers: R-BUILD-008
Kind: generated-test

```gherkin
Given a workspace w whose only source is t.csv ("id\n1\n") and the fake dmt, and a template with main.t (id INTEGER)
  and main.dmt_audit (invocation_id VARCHAR PRIMARY KEY, status VARCHAR, started_at TIMESTAMPTZ) holding
  ('a', 'success', 2026-01-01T00:00:00Z)
When main(["build", "--workspace", w]) is called, then t.csv is rewritten as "id\n2\n" and the template's
  dmt_audit row is replaced by ('b', 'success', 2026-01-02T00:00:00Z), and main is called again, then
  t.csv is rewritten as "id\n3\n" and the row is replaced by ('c', 'success', 2026-01-03T00:00:00Z), and main is called again
Then each returns 0, and main.dmt_audit at duckdb_path holds exactly a, b and c, and main.t holds exactly (3)

When t.csv is rewritten as "id\n4\n", the template's row is replaced by ('d', 'success', 2026-01-04T00:00:00Z),
  and the test replaces record-loader's carry_audit with a stub that raises LoadError("boom")
Then main returns 1, stderr contains "factpull: load failed: boom", main.dmt_audit at duckdb_path still
  holds exactly a, b and c, main.t holds exactly (3), and no file <duckdb_path>.next exists
```
