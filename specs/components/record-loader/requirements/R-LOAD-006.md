# R-LOAD-006

**R-LOAD-006** — For `postgres`, `load` MUST do the steps of the interface's "Loading into PostgreSQL" section, MUST NOT use `CASCADE`, and MUST NOT change a row of any table other than the build's tables; when another table refers to one of them it MUST raise `LoadError` naming that table and change nothing.
