# AC-BUILD-027

Covers: R-BUILD-001
Kind: generated-test

```gherkin
Given a workspace whose [output] sets history = true and [model] provider "none", whose sources folder holds items.csv
  ("id,qty\n1,2\n2,5\n"), and whose DuckDB template has the table items (id BIGINT, qty BIGINT)
When main(["build", "--workspace", w]) is called with the fake dmt
Then it returns 0, stdout's last two lines are "Build complete" and a line starting
  "History: 2 new version(s), 0 deleted, in 1 table(s) -> " and ending with the path of "factpull.history.duckdb" beside
  the DuckDB file, that file exists, and build.json, read with json, has "history": true

When main(["build", "--workspace", w, "--force"]) is called again
Then it returns 0 and stdout's last line starts "History: 0 new version(s), 0 deleted, in 0 table(s) -> "

When the history file's history_meta format row is set to "9" (with duckdb), the SHA-256 of the history file, the
  DuckDB file and build.json are taken, the dmt log is emptied, and main(["build", "--workspace", w, "--force"]) is called
Then it returns 3, stderr is "factpull: the history <its path> has format 9, newer than this Factpull reads (1); upgrade
  Factpull, or set history = false under [output]\n", the dmt log is empty, and the three SHA-256 values are unchanged
```
