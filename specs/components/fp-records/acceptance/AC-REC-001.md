# AC-REC-001

Covers: R-REC-001
Kind: generated-test

```gherkin
Given a Fact of kind "attribute" for entity "Jane Doe" of type "person",
  attribute "job_title", value "CFO", value_type "string", with Evidence
  for source "sources/memo.md" at Location start 0, end 15, quote
  "Jane Doe as CFO", confidence 0.9
When fact_from_dict(to_dict(f)) is called
Then the result equals f, its evidence is an Evidence instance, its
  location is a Location instance, and json.dumps(to_dict(f)) succeeds
```
