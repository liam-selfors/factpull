# R-BUILD-001

**R-BUILD-001** — `main(["build", ...])` MUST run the interface's "Steps" 1 to 10 in order with the arguments stated, handle table, tree, log and conversation sources as steps 2, 3 and 5a state, skip every other source, save the state of every discovered source and `build.json` after a successful run, stop at step 2a when the workspace is up to date and `--force` was not given, and for `duckdb` deploy and load into the next database and swap it in as steps 6 to 9a state, leaving the previous database untouched when a step before 9 fails.
