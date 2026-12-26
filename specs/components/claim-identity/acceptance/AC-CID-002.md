# AC-CID-002

Covers: R-CID-001
Kind: generated-test

```gherkin
Given the JSON file examples/fixtures/claim-joins.json, read from the first of these that holds it: the parent of the
  gen directory holding claim_identity.py, then each directory above this test file (a mutation run copies only gen/
  elsewhere, so the code's own root may not hold examples/), whose "pairs" are 123 hand-checked pairs {"n", "correct", "earlier", "later"} of
  observations and whose "sources" maps each run_id to its source id
When score(pair["later"], pair["earlier"], sources) is computed for every pair
Then every pair whose "correct" is true scores at least MIN_SCORE (119 pairs),
  the pairs numbered 2, 16 and 24 score 0, and the pair numbered 19 scores 2
```
