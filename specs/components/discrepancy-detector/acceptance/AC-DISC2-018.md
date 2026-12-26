# AC-DISC2-018

Covers: R-DISC2-006
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with pass-1 runs, model "m", prompt_version "p", started_at "2026-12-20T10:00:00Z":
    r1 for "a" (hash "ha") and r2 for "b" (hash "hb"),
  and observations (claim_key from fact-ledger claim_key, evidence quote "q", confidence 0.9):
    o1 (r1, message_id "a1"): attribute project "Alpha" attribute "cost" value "1000";
    o2 (r2, message_id "b1"): attribute project "Alpha" attribute "cost" value "2000"
  and current {"a": "ha", "b": "hb"}, and said {"a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]}, "b": {"b1": ["2024-05-01T10:00:00Z", "time", "pA"]}}
  (a change over time, so no value_conflict is detected) and one event: "resolved" for
  discrepancy_id("value_conflict", <the claim's key>) (actor "person:liam", value "1500", fingerprint None,
  at "2026-12-20T12:00:00Z")
When detect is called with now "2026-12-20T13:00:00Z"
Then the claim's current_value is "1500" (the person's value stands though no conflict is detected now)
And new_events holds no event for that discrepancy id
```
