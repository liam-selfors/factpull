# AC-TAB-007

Covers: R-TAB-005
Kind: generated-test

```gherkin
Given a file "big.csv" containing "id,body\n1,\"" + "a,\r\n" * 100000 + "\"\n2,x\n"
When read_table(path) is called
Then it returns a Table with columns ["id", "body"] and 2 rows, the first row's body
  being ("a,\r\n" * 100000) stripped of surrounding whitespace and the second ["2", "x"]

Given a file "bad.csv" containing "a,b\n1,2\n" and csv.reader monkeypatched to raise
  csv.Error("boom") when called
When read_table(path) is called
Then it raises TableReadError whose message contains "bad.csv" and "boom"
```
