# AC-CID-002

Covers: R-CID-001
Kind: generated-test

```gherkin
Given the JSON file examples/fixtures/claim-joins.json, found in the nearest directory above the test file that holds
  it (the repository root; the module may run from a copy of gen elsewhere, so not found from the module's path), whose "pairs" are 123 hand-checked pairs {"n", "correct", "earlier", "later"} of
  observations and whose "sources" maps each run_id to its source id
When score(pair["later"], pair["earlier"], sources) is computed for every pair
Then every pair whose "correct" is true scores at least MIN_SCORE (119 pairs),
  the pairs numbered 2, 16 and 24 score 0, and the pair numbered 19 scores 2
```
