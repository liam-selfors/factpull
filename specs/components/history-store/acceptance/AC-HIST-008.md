# AC-HIST-008

Covers: R-HIST-005 R-HIST-007
Kind: generated-test

```gherkin
Given the fixture of AC-HIST-002 recorded with b (build 1, 2026-12-02 10:00 UTC), then changed as in AC-HIST-003's
  first step and recorded with built_at 2026-12-05 10:00 UTC and previous_history False (build 2)
Then gap_log holds one row (1, 2, "history was off")

When open_as_of("duckdb", d/"cur.duckdb", "", at) is called with at = 2026-12-03 12:00 UTC
Then it returns an AsOf whose starts is 2026-12-02 10:00 UTC, tables are ["claim", "claim_value", "customers", "decision",
  "entity", "lines", "pairs"], and warnings is ["history was off between 2026-12-02T10:00:00+00:00 and
  2026-12-05T10:00:00+00:00; changes made then were recorded at 2026-12-05T10:00:00+00:00"]
And on its connection, select row_key, city from customers order by 1 returns ("c1", "Oslo") and ("c2", "Rome"), the
  result's columns start with row_key, recorded_from, valid_from, valid_to, then customer_id, name, city
And select * from fact raises a DuckDB error (the table does not exist), and so does a query of a table named
  dmt_audit

When open_as_of is called with at = 2026-12-06 00:00 UTC
Then warnings is [] and customers holds c1 ("Bergen") and c3, not c2

When open_as_of is called with at = 2026-12-01 00:00 UTC
Then it raises HistoryError whose message is "history starts at 2026-12-02T10:00:00+00:00; nothing was recorded before it"

Given a directory with a current file and no history
When open_as_of is called
Then it raises HistoryError whose message is "no history at <the history file's path>; builds keep one when history is
  true under [output]"

Given the fixture recorded with previous_history None, and then again with previous_history True
Then gap_log is empty
```
