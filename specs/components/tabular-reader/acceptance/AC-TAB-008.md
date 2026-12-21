# AC-TAB-008

Covers: R-TAB-006
Kind: generated-test

```gherkin
Given a file "gaps.csv" containing "\nid,note\n1,a\n\n,\n2,\"x\ny\"\n3,b\n"
When read_table(path) is called
Then its rows are [["1", "a"], ["2", "x\ny"], ["3", "b"]] and its lines are [3, 6, 8]

Given a workbook "book.xlsx" with one sheet "S" whose rows 1 to 5 are
  (empty), ("id", "v"), ("1", "a"), (empty), ("2", "b")
When read_table(path, "S") is called
Then its rows are [["1", "a"], ["2", "b"]] and its lines are [3, 5]
```
