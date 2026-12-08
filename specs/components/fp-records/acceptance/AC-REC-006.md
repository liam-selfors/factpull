# AC-REC-006

Covers: R-REC-001
Kind: generated-test

```gherkin
Given a Source with source_id "sources/customers.csv", kind "table", path
  "/w/sources/customers.csv", content_hash of 64 "a" characters,
  media_type "text/csv" and meta {"sheet": null}
When to_dict(s) is called
Then its keys are exactly ["source_id", "kind", "path", "content_hash",
  "media_type", "meta"] in that order, and source_from_dict of it equals s

Given a Chunk with source_id "sources/memo.md", index 2, start 10, end 15,
  text "hello" and page 3
When chunk_from_dict(to_dict(c)) is called
Then the result equals c and to_dict(c)["page"] is 3
```
