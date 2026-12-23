# AC-HIST-007

Covers: R-HIST-006
Kind: generated-test

```gherkin
Given the fixture of AC-HIST-002, and a helper that runs record in a child process (multiprocessing with the "spawn"
  start method, or subprocess running sys.executable) with an on_table callback that, after the k-th table, sends
  SIGKILL to its own process id (os.kill(os.getpid(), signal.SIGKILL)), and waits for that child to end
When record is killed this way at k = 1, 2 and 7 (the first, a middle and the last table) on a directory with no
  history file
Then after each kill the file d/"cur.history.duckdb" does not exist and check returns None
And a following record in the same process, without a callback, succeeds, leaves no ".tmp" file, and its history equals
  that of an uninterrupted record on a fresh copy of the fixture: the same tables, each with the same rows (compared
  sorted, every column)

Given the fixture recorded once (build 1), then changed as in AC-HIST-003's first step (four tables change)
When record (built_at 2026-12-03 10:00 UTC) is killed this way at k = 1, 2 and 4, each time from that same state
Then after each kill check returns {"format": 1, "builds": 1}, build_log holds 1 row, every history table holds
  exactly the rows it held before (compared sorted, every column), as do history_meta, schema_log, table_state and
  row_state
And a following record without a callback returns the same versions, deleted, tables and causes as AC-HIST-003's
  second build, and its history equals that of an uninterrupted record on a fresh copy
```
