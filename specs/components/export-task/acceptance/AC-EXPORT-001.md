# AC-EXPORT-001

Covers: R-EXPORT-001
Kind: generated-test

```gherkin
Given each of the argument lists ["export"], ["export", "pdf"], ["export", "erd", "--format", "png"],
  ["export", "erd", "--format"], ["export", "erd", "--out", "a", "--out", "b"],
  ["export", "dbt", "--format", "dbml"] and ["export", "erd", "extra"]
When main is called with it
Then it returns 3, prints nothing to stdout, and prints exactly the interface's usage line to stderr
```
