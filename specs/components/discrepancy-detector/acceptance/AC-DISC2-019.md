# AC-DISC2-019

Covers: R-DISC2-006
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with one pass-1 run per source, model "m", prompt_version "p", started_at
    "2026-12-20T10:00:00Z": r1 for "pm.eml" (hash "h1") and r2 for "ceo.eml" (hash "h2"),
  and observations (claim_key from fact-ledger claim_key, evidence quote "q", confidence 0.9):
    o1 (r1, message_id "m1"): attribute organization "Acme" attribute "revenue" value "8M";
    o2 (r2, message_id "c1"): attribute organization "Acme" attribute "revenue" value "50M"
  and no events, and current {"pm.eml": "h1", "ceo.eml": "h2"}
When detect(ledger, current, now="2026-12-20T11:00:00Z",
    said={"pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", "pB"]}, "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]}})
  is called
Then the claim's current_value is "8M" (the newest is shown)
And no discrepancy has kind superseded
And the claim gives a ("value_conflict", "open") discrepancy with values ["50M", "8M"] and suggested_check
  "Different speakers give different values: 8M (pm.eml, 2024-03-09) and 50M (ceo.eml, 2024-03-02). Showing the newest. It may have changed, one may be wrong, or they may be about different things."

When detect is called with both entries' speakers "pA"
Then the claim gives a ("superseded", "accepted") discrepancy and no value_conflict, and the claim's current_value is "8M"

When detect is called with said {"pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time"]}, "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]}}
Then the claim gives a ("value_conflict", "open") discrepancy (a statement with no speaker is never a change)

When detect is called with both entries' speakers None
Then the claim gives a ("value_conflict", "open") discrepancy and the claim's current_value is "8M"

Given also a run r3 for "ceo2.eml" (hash "h3", pass 1, started_at "2026-12-20T10:00:00Z") with
    o3 (r3, message_id "c2"): attribute organization "Acme" attribute "revenue" value "8M",
  and current also mapping "ceo2.eml" to "h3"
When detect is called with the first said plus {"ceo2.eml": {"c2": ["2024-03-12T10:00:00Z", "time", "pA"]}}
Then no discrepancy has kind value_conflict (pA's own later statement agrees with the newest value, so pA changed it)
And the claim gives a ("superseded", "accepted") discrepancy and the claim's current_value is "8M"
```
