# R-LOAD-005

**R-LOAD-005** — `load` MUST accept a batch's `provenance` as any one-pass iterable, iterate it exactly once, count the rows it yields, raise `LoadError` and leave every table as it was when iterating it raises, and stream rows and provenance to the database as the interface's "Loading" section states.
