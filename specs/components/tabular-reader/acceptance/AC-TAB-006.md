# AC-TAB-006

Covers: R-TAB-004
Kind: generated-test

```gherkin
Given a file "messy.csv" containing "id,,id,name\n1,x,2\n3,y,4,Zed,extra\n"
When read_table(path) is called
Then its columns are ["id", "column_2", "id_2", "name", "column_5"]
  and its rows are [["1", "x", "2", None, None], ["3", "y", "4", "Zed", "extra"]]
```
