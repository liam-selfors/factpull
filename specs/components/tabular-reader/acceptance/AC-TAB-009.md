# AC-TAB-009

Covers: R-TAB-001
Kind: generated-test

```gherkin
Given a file "u.csv" whose bytes are the text "item,price\nCafé,3\n" in UTF-16 LE after the mark "\xff\xfe"
When read_table(path) is called
Then its columns are ["item", "price"] and its rows are [["Café", "3"]]

Given a file "n.csv" whose bytes are the same text in UTF-16 BE with no mark
When read_table(path) is called
Then its rows are [["Café", "3"]]

Given a file "d.csv" whose bytes are "item,price\nCaf\xc3\xa9,3\nCr\xc3\xa8me,\xff\n" (UTF-8 with one bad byte)
When read_table(path) is called
Then its rows are [["Café", "3"], ["Crème", "\udcff"]]
```
