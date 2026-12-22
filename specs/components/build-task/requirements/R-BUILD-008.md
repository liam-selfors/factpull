# R-BUILD-008

**R-BUILD-008** — For `duckdb`, the database a build swaps in MUST hold the previous database's `dmt_audit` rows as well as the build's own apply, as the interface's step 9a states, and a failure to carry them MUST leave the previous database as it was.
