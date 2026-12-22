# R-LOAD-007

**R-LOAD-007** — `empty_tables` MUST do what the interface's "Emptying tables before a model change" section states: empty every existing Factpull table in one statement only when a changed table holds a row, never use `CASCADE`, never change a row of any other table, and change nothing when it raises `LoadError`.
