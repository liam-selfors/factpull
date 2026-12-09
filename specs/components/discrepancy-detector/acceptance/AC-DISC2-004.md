# AC-DISC2-004

Covers: R-DISC2-004
Kind: generated-test

```gherkin
Given an empty temporary directory r, which has no gen subdirectory, and a fact-ledger Ledger with no runs, observations or events
When detect(ledger, {}, now="2026-12-09T11:00:00Z", repo_root=r) is called
Then it returns Detection(claims=[], values=[], discrepancies=[], new_events=[]),
  because fact-ledger was loaded from the tool root (the parent of the gen directory holding discrepancy_detector.py)
```
