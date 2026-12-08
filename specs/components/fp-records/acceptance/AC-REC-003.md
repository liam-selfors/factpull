# AC-REC-003

Covers: R-REC-002
Kind: generated-test

```gherkin
Given two Facts identical except that one has confidence 0.4 and the
  other 0.9, and a third Fact whose value is "CEO" instead of "CFO"
When fact_id is called on each
Then the first two ids are equal, the third differs, and every id is
  16 lowercase hex characters
```
