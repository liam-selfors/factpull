# AC-TING-001

Covers: R-TING-001
Kind: generated-test

```gherkin
Given a temporary folder with b.csv ("id,name\n1,Ann\n") and a.csv ("id,name\n1,Bob\n"),
  two Source values of kind "table" whose source_ids are "sources/b.csv" and "sources/a.csv",
  and the real readers and table-profiler
When read_tables([source of b.csv, source of a.csv]) is called
Then tables[0]["source_id"] is "sources/a.csv" and tables[1]["source_id"] is "sources/b.csv",
  profiles[0].name and tables[0]["entity"] are "a", profiles[1].name and tables[1]["entity"] are "b",
  tables[0]["columns"] is ["id", "name"] and tables[0]["rows"] is [["1", "Bob"]],
  and len(where) is 2

Given two sources sources/x/t.csv and sources/y/t.csv, each "id\n1\n"
When read_tables is called with both
Then the profile names are "t" and "t_2"

When read_tables([]) is called
Then profiles, inclusions, tables and where are all empty

Given a source of kind "tree" whose file bad.json holds "{\"a\": }"
When read_tables is called with it
Then it raises an instance of one of READ_ERRORS, and TreeReadError is in READ_ERRORS
```
