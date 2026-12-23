# AC-HIST-001

Covers: R-HIST-001 R-HIST-007
Kind: generated-test

```gherkin
When history_path is called with "/w/factpull.duckdb", "/w/db" and "/w.d/db"
Then it returns "/w/factpull.history.duckdb", "/w/db.history.duckdb" and "/w.d/db.history.duckdb"

Given tz = zoneinfo.ZoneInfo("America/New_York")
When parse_as_of is called with ("2026-12-20", tz), ("2026-12-20T15:00", tz), ("2026-12-20T15:00+01:00", tz)
Then it returns 2026-12-20 23:59:59.999999 in tz, 2026-12-20 15:00 in tz, and 15:00 at offset +01:00
And parse_as_of("last week", tz) raises HistoryError whose message is "bad --as-of value last week: use a date
  (2026-12-20) or a date and time (2026-12-20T15:00, with an optional offset)"

Given a temporary directory d and duckdb_path d/"f.duckdb"
When check("duckdb", duckdb_path, "") is called with no history file
Then it returns None

When the history file holds the bytes b"not a database" and check is called
Then it raises HistoryError whose message starts "cannot read the history <its path>: " and ends "; restore it from a
  backup, move it away to start a new history, or set history = false under [output]", and the file's bytes are unchanged

When the history file is a DuckDB file holding only a table t (x INTEGER) and check is called
Then it raises HistoryError whose message contains ": no history_meta table; restore it", and the file's SHA-256 is unchanged

When the history file is a DuckDB file with tables history_meta (key VARCHAR PRIMARY KEY, value VARCHAR) holding
  ("format", "2") and build_log (build_id BIGINT) and check is called
Then it raises HistoryError whose message is "the history <its path> has format 2, newer than this Factpull reads (1);
  upgrade Factpull, or set history = false under [output]", and the file's SHA-256 is unchanged

When history_meta instead holds ("format", "one") and check is called
Then it raises HistoryError whose message contains ": no format in history_meta; "

When history_meta instead holds ("format", "1") and build_log holds 2 rows (build_id 1 and 2) and check is called
Then it returns {"format": 1, "builds": 2}
```
