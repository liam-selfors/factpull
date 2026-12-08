# AC-TAB-005

Covers: R-TAB-003
Kind: generated-test

```gherkin
Given a file "notes.json" containing "{}"
When read_table(path) is called
Then it raises TableReadError whose message contains "unsupported"

Given a file "blank.csv" containing "\n  \n"
When read_table(path) is called
Then it raises TableReadError whose message contains "empty"

Given a file "head.csv" containing "a,b\n"
When read_table(path) is called
Then it returns Table(name="head", columns=["a", "b"], rows=[])
```
