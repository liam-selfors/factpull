# R-RUN-001

**R-RUN-001** — `run_dmt` MUST start `dmt_command` with `args` as the interface's "Running" section states and return a `DmtResult` with `args`, `exit_code`, `ok`, `timed_out`, `stdout`, `stderr`, `diagnostics` and `tests` filled as stated; it MUST raise `DmtNotFound` when the command cannot be started, and on timeout kill the process and return `exit_code` `-1` with `timed_out` `True`.
