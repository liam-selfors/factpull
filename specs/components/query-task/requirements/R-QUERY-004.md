# R-QUERY-004

**R-QUERY-004** — `main` MUST attach the history file read-only as `history` when it exists, go on with a one-line note when it cannot, and with `--as-of` run the SQL against the tracked tables as of that moment, printing the moment and any warnings to stderr, as the interface's "As of a moment" section states.
