# AC-BUILD-029

Covers: R-BUILD-001
Kind: generated-test

```gherkin
Given the workspace of AC-BUILD-027 after its first build
When history-store's record is replaced by a stub raising its HistoryError with the
  message "history check failed: items key 1: recorded twice in one build; the history was not changed", items.csv
  gets the row "3,1", the template gets that row too, and main(["build", "--workspace", w]) is called
Then it returns 1, stderr's last two lines are "factpull: history check failed: items key 1: recorded twice in one
  build; the history was not changed" and "factpull: the database was built; set history = false under [output] to
  build without history", the DuckDB file's items holds 3 rows, and build.json is byte-identical to before the call

When the stub is removed, factpull.toml sets history = false, and main is called
Then it returns 0, stdout has no line starting "History:", and build.json has "history": false

When factpull.toml sets history = true again and main is called
Then it returns 0, and the history file's gap_log holds one row whose reason is "history was off"
```
