# R-BUILD-006

**R-BUILD-006** — For `duckdb`, `main(["build", ...])` MUST stop before changing anything, listing them, when the database file holds objects Factpull did not create, and with `--replace` MUST go ahead and replace them, as the interface's step 2b states (D7).
