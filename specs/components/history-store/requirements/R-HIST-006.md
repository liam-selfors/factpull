# R-HIST-006

**R-HIST-006** — `record` MUST change an existing history only in one transaction and create a new DuckDB history file only by moving a complete temporary file into place, so that after any error, failed check or killed process the history is exactly as before the call; it MUST run the checks and raise `HistoryCheckError` with the stated message when one fails.
