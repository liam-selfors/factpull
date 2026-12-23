# History Store — Non-Functional Constraints

- **Standard library**, plus `PyYAML`, `duckdb` and, imported only when the target is `postgres`, `psycopg`. No model call and no network other than the PostgreSQL connection.
- **Never damages the history.** Every change to an existing history is made in one transaction: on any error, a failed check or a killed process, the history is as it was before the call. A new DuckDB history file appears under its final name only complete.
- **Reads the current database only.** It never writes to the current tables or the current DuckDB file.
- **Widen only.** It never drops, renames or narrows a history table or column, and never deletes or changes a recorded version.
- **Scale.** With a tracked table of 200,000 rows of 6 columns already recorded: recording a build in which nothing changed takes under 0.5 seconds; recording a build in which 5,000 of its rows changed takes under 2 seconds; `<table>_as_of` on it returns in under 1 second.
