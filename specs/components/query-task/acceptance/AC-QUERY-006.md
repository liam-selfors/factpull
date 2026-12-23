# AC-QUERY-006

Covers: R-QUERY-004
Kind: generated-test

```gherkin
Given TZ set to "UTC" (monkeypatch.setenv and time.tzset, restored after), a workspace w whose factpull.toml is empty,
  its DuckDB file w/"factpull.duckdb" with the table customers (customer_id VARCHAR, city VARCHAR) holding ("c1", "Oslo"),
  a model file listing customers (primary_key ["customer_id"]), history-store's record called with built_at
  2026-12-02 10:00 UTC, then customers' city set to "Bergen" and record called with built_at 2026-12-04 10:00 UTC
  (BuildInfo otherwise as history-store's AC-HIST-002 gives it)
When main(["query", "select city from customers", "--workspace", w, "--no-header"]) is called
Then it returns 0 and stdout is "Bergen\n"

When main(["query", "select count(*) from history.customers_periods", "--workspace", w, "--no-header"]) is called
Then it returns 0 and stdout is "2\n"

When main(["query", "select city from customers", "--workspace", w, "--no-header", "--as-of", "2026-12-03"]) is called
Then it returns 0, stdout is "Oslo\n", and stderr is "factpull: as of 2026-12-03T23:59:59.999999+00:00\n"

When the same is called with "--as-of" "2026-12-01"
Then it returns 1 and stderr is "factpull: history starts at 2026-12-02T10:00:00+00:00; nothing was recorded before it\n"

When the same is called with "--as-of" "soon"
Then it returns 3 and stderr starts "factpull: bad --as-of value soon: "

When main(["query", "select * from fact", "--workspace", w, "--as-of", "2026-12-05"]) is called
Then it returns 1 and stderr's last line starts "factpull: " (fact does not exist as of then)

When the history file's bytes are replaced by b"broken" and main(["query", "select city from customers", "--workspace",
  w, "--no-header"]) is called
Then it returns 0, stdout is "Bergen\n", and stderr is one line starting "factpull: history not attached: "
```
