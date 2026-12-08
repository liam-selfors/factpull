# R-CFG-003

**R-CFG-003** — For each connection, `load_config` MUST raise `ConfigError` (key `connections[<i>].name` or `connections[<i>].url`) when `name` is missing, does not match `^[a-z][a-z0-9_]*$` or repeats an earlier connection's name, or when `url` is missing or its scheme is not `duckdb`, `sqlite` or `postgresql`. It MUST replace each `${NAME}` in a connection `url` and in `output.postgres_url` with `environ[NAME]`, and raise `ConfigError` naming that key and `NAME` when `NAME` is not in `environ`.
