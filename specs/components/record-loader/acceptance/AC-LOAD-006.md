# AC-LOAD-006

Covers: R-LOAD-003
Kind: generated-test

```gherkin
Given a DuckDB file with main.a (id INTEGER) holding (1) and main.b (id INTEGER) holding (5),
  and two RowBatches: "a" with rows [["2"]] and "b" with rows [["not a number"]]
When load("duckdb", path, "", "main", batches) is called
Then it raises LoadError whose message contains "not a number",
  main.a still holds exactly (1), main.b still holds exactly (5),
  and no factpull_provenance table exists

Given duckdb_path pointing into a directory that does not exist
When load("duckdb", path, "", "main", [a batch]) is called
Then it raises LoadError
```
