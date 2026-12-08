# AC-DISC-001

Covers: R-DISC-001
Kind: generated-test

```gherkin
Given the paths "a/Report.PDF", "b/data.jsonl", "notes.markdown", "x.tar.csv", "README", "photo.png"
When detect_kind is called on each
Then it returns ("text", "application/pdf"), ("tree", "application/x-ndjson"),
  ("text", "text/markdown"), ("table", "text/csv"), None and None respectively
```
