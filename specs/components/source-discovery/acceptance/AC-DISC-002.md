# AC-DISC-002

Covers: R-DISC-002
Kind: generated-test

```gherkin
Given a workspace w with files sources/customers.csv (bytes "id\n1\n"),
  sources/sub/memo.md, sources/.hidden.csv, sources/.git/config.json,
  sources/image.png and sources/skip.log
When discover([w/sources], ["*.log"], w) is called
Then it returns exactly two Sources, with source ids "sources/customers.csv"
  and "sources/sub/memo.md" in that order, the first with kind "table",
  media_type "text/csv", path the absolute file path, meta {} and
  content_hash equal to hashlib.sha256(b"id\n1\n").hexdigest()
```
