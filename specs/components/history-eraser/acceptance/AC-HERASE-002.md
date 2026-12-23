# AC-HERASE-002

Covers: R-HERASE-001
Kind: generated-test

```gherkin
Given a real PostgreSQL server started and stopped by the test exactly as history-store's AC-HIST-010 states, its URL
  url, public.customers holding ("c1", "Zoë", "Oslo") and ("c2", "Bo", "Rome") as there, recorded with history-store's
  record("postgres", "", url, model, b), and a session-level hook that records every statement the eraser runs
  (psycopg's connection is not faked; statements are read from pg_stat_activity or by wrapping psycopg.connect)
When erase("postgres", "", url, name="zoë", apply=True) is called
Then it returns keys {"customers": ["c1"]}, versions 1, applied True; factpull_history.customers holds no row whose
  row_key is "c1"; factpull_history.erase_log holds one row with keys 1; public.customers still holds both rows
And a statement starting "VACUUM FULL" (case-insensitive) naming factpull_history.customers was run after the commit
```
