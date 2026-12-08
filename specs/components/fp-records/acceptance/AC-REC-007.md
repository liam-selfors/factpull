# AC-REC-007

Covers: R-REC-002
Kind: generated-test

```gherkin
Given a Fact f of kind "entity" for entity "Acme Corp" of type "company"
  with Evidence for source "sources/memo.md" at Location start 0, end 9,
  quote "Acme Corp", confidence 0.7
When fact_id(f) is called
Then it equals the first 16 characters of the SHA-256 hex digest of
  json.dumps(d, sort_keys=True, separators=(",", ":")), where d is
  to_dict(f) with d["evidence"]["confidence"] deleted
  and to_dict(f)["evidence"]["confidence"] is still 0.7 afterwards
```
