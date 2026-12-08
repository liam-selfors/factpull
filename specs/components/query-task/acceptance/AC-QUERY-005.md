# AC-QUERY-005

Covers: R-QUERY-003
Kind: generated-test

```gherkin
Given an empty temporary directory r, which has no gen subdirectory, and a workspace w whose
  factpull.toml sets output.duckdb_path to a file in which the test created main.t (x INTEGER) with rows (1), (2)
When main(["query", "select sum(x) as s from t", "--no-header", "--workspace", w], repo_root=r) is called
Then it returns 0 and stdout is "3\n",
  because fp-config was loaded from the tool root (the parent of the gen directory holding query_task.py)

When main(["query", "select * from nope", "--workspace", w]) is called
Then it returns 1, stdout is empty, and stderr is a single line that starts with "factpull: ",
  contains "nope", and ends with "\n"
```
