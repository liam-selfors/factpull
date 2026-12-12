# AC-BUILD-009

Covers: R-BUILD-001
Kind: generated-test

```gherkin
Given a workspace w with factpull.toml defaults whose sources folder holds t.csv ("id\n1\n"), whose DuckDB file already has
  table t (column id BIGINT), and a fake dmt that appends all its arguments, joined by spaces, as one line to a log file,
  exits 0, and prints "Tests: 1 passed, 0 failed, 0 errored" for "test"
When main(["build", "--workspace", w]) is called
Then it returns 0 and the log's lines are exactly "compile", "plan", "apply --allow-destructive" and "test", in that order
```
