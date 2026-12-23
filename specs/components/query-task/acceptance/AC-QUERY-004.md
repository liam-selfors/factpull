# AC-QUERY-004

Covers: R-QUERY-003
Kind: generated-test

```gherkin
Given no workspace anywhere above the current directory
When each of these is called: main(["query"]), main(["query", "--no-header"]),
  main(["query", "select 1", "--workspace"]), main(["query", "select 1", "--bogus"])
  and main(["query", "select 1", "select 2"])
Then each returns 3, prints nothing to stdout, and prints exactly
  "factpull: usage: factpull query SQL [--workspace DIR] [--no-header] [--as-of WHEN]\n" to stderr
```
