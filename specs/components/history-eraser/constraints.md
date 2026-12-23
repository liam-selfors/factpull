# History Eraser — Non-Functional Constraints

- **Standard library**, plus `duckdb` and, imported only when the target is `postgres`, `psycopg`; `history-store` through dependency loading.
- **Never damages the history.** Without `apply` it only reads. With `apply`, a DuckDB history is replaced only by a complete new file that passed the checks; a PostgreSQL history changes in one transaction.
- **Leaves nothing behind.** No erased value stays in the DuckDB history file's bytes; no `.tmp` or `.wal` file is left; the log holds counts only.
