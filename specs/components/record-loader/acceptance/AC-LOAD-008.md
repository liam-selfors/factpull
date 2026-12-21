# AC-LOAD-008

Covers: R-LOAD-004
Kind: generated-test

```gherkin
Given a DuckDB file in a temporary directory with table main.notes (note_id INTEGER, body VARCHAR)
  and one batch for "notes" with columns ["note_id", "body"], types ["integer", "string"], rows
  [["1", "a\r\nb"], ["2", "c\rd"], ["3", "x" * 3000000]] and no provenance
When load("duckdb", path, "", "main", [batch]) is called
Then it returns {"notes": 3, "factpull_provenance": 0} and main.notes read back ordered by
  note_id holds exactly (1, 'a\r\nb'), (2, 'c\rd') and (3, 'x' * 3000000)

Given the same table holding one row (9, 'keep') and a batch for "notes" with rows
  [["1", "ok"], ["2", "bad \ud800 text"]]
When load("duckdb", path, "", "main", [batch]) is called
Then it raises LoadError, and main.notes still holds exactly (9, 'keep')
```
