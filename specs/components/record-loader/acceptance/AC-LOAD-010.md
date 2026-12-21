# AC-LOAD-010

Covers: R-LOAD-004
Kind: generated-test

```gherkin
Given a DuckDB file in a temporary directory with table main.tags (value VARCHAR)
  and one batch for "tags" with columns ["value"], types ["string"],
  rows [[None], ["\\N"], [""], ["x"]] and no provenance
When load("duckdb", path, "", "main", [batch]) is called
Then it returns {"tags": 4, "factpull_provenance": 0} and main.tags holds exactly the values
  None, '\\N' (a backslash then N), '' and 'x'
```
