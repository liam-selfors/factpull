# AC-TDEC-002

Covers: R-TDEC-002
Kind: generated-test

```gherkin
Given reset_reads() was called
When decode(b"Jos\xe9", "a.csv"), decode(b"ok", "b.csv") and
  decode(b"\xff\xfeA\x00", "c.zip", "general/2025-03-01.json") are called
Then reads() is [["a.csv", None, "cp1252"], ["c.zip", "general/2025-03-01.json", "utf-16-le"]]
And changing the list reads() returned does not change a later reads()
When reset_reads() is called
Then reads() is []

Given a file "t.csv" whose bytes are b"name\nJos\xe9\n"
When read_text(path) is called after reset_reads()
Then it returns "name\nJosé\n" and reads() is [[path, None, "cp1252"]]
```
