# AC-DISC2-015

Covers: R-DISC2-006
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with one pass-1 run r1 for source "box.mbox" (hash "h1", model "m", prompt_version "p",
    started_at "2026-12-20T10:00:00Z"),
  and observations (claim_key from fact-ledger claim_key, evidence quote "q", confidence 0.9,
    location {"start": <start>}):
    o1 (r1, message_id "a", start 100): attribute project "Alpha" attribute "cost" value "2000";
    o2 (r1, message_id "b", start 900): attribute project "Alpha" attribute "cost" value "1000"
  and no events, and current {"box.mbox": "h1"}
When detect(ledger, current, now="2026-12-20T11:00:00Z",
    said={"box.mbox": {"a": ["2024-03-04T10:00:00Z", "time", "pA"], "b": ["2024-01-15T09:00:00Z", "time", "pA"]}}) is called
Then the claim's current_value is "2000" (message b comes later in the file but was sent earlier)
And the claim gives a ("superseded", "accepted") discrepancy with values ["1000", "2000"]

When detect is called with said {"box.mbox": {"a": ["2024-03-04T10:00:00Z", "time", "pA"], "b": ["2024-03-04T10:00:00Z", "time", "pA"]}}
Then the claim's current_value is "1000" (at the same time, the later position counts)

When detect is called with said None
Then the claim's current_value is "1000"
```
