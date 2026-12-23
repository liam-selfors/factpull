# AC-HIST-009

Covers: R-HIST-003
Kind: generated-test

```gherkin
Given a temporary directory d, a DuckDB file d/"cur.duckdb" with a table big (id BIGINT, a VARCHAR, b VARCHAR,
  n BIGINT, x DOUBLE, t TIMESTAMPTZ) holding 200,000 rows (id 1 to 200,000, a = 'a' || id, b = 'b' || (id % 97),
  n = id * 3, x = id / 7.0, t = 2026-12-01 UTC plus id seconds), made with one INSERT ... SELECT FROM range(...),
  a model with that one table (primary_key ["id"]), and record called once (build 1)
When record is called again with nothing changed
Then it returns versions 0 and deleted 0, and the call's wall time (time.perf_counter around it) is under 0.5 seconds

When 5,000 rows get a new b (UPDATE ... WHERE id <= 5000) and record is called again
Then it returns versions 5000 and deleted 0, the history table big holds 205,000 rows, and the call takes under 2 seconds

When select count(*) from big_as_of(<build 2's recorded_at>) runs on a connection to the history file
Then it returns 200,000 and takes under 1 second
```
