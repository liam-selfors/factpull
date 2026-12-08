# Record Loader — Non-Functional Constraints

- **Standard library**, plus `duckdb` and, imported only when the target
  is `postgres`, `psycopg`.
- **Only this component and database-reader open database connections.**
- **Atomic.** One `load` call runs in one transaction: on any error
  nothing it wrote remains.
- **Scale.** Loading 1,000,000 rows into DuckDB completes in under 60
  seconds.
