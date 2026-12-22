# R-LOAD-008

**R-LOAD-008** — `carry_audit` MUST copy into `next_path`'s `main.dmt_audit` the rows of `previous_path`'s that it lacks, by `invocation_id`, with the columns both tables have, in one transaction, leaving `previous_path` unchanged, as the interface's "Carrying dmt's audit history" states, and MUST do nothing and return 0 when either file or either table is missing.
