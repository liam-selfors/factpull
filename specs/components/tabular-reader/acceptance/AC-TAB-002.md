# AC-TAB-002

Covers: R-TAB-001
Kind: generated-test

```gherkin
Given a file "prices.csv" whose bytes are "item,price\nCaf\xe9,3\n" in cp1252 (not valid UTF-8)
When read_table(path) is called
Then its rows are [["Café", "3"]]

Given a file "t.tsv" containing "a\tb\n1\t2\n"
When read_table(path) is called
Then its columns are ["a", "b"] and its rows are [["1", "2"]]

Given a file "one.csv" containing "only\nx\n"
When read_table(path) is called
Then its columns are ["only"] and its rows are [["x"]]
```
