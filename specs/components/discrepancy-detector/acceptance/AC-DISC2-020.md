# AC-DISC2-020

Covers: R-DISC2-006
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with pass-1 runs, model "m", prompt_version "p", started_at "2026-12-20T10:00:00Z":
    r1 for "a" (hash "ha") and r2 for "b" (hash "hb"),
  and observations (claim_key from fact-ledger claim_key, evidence quote "q", confidence 0.9):
    o1 (r1, message_id "a1"): attribute project "Alpha" attribute "cost" value "1000";
    o2 (r2, message_id "b1"): attribute project "Alpha" attribute "cost" value "2000"
  and current {"a": "ha", "b": "hb"}, said S = {"a": {"a1": ["2024-01-05T10:00:00Z", "time", "pA"]},
    "b": {"b1": ["2024-03-02T10:00:00Z", "time", "pA"]}} and names {"pA": "Ann"}
When detect(ledger, current, now="2026-12-20T11:00:00Z", said=S, names={"pA": "Ann"}) is called
Then the claim gives a ("superseded", "accepted") discrepancy with suggested_check
  "Ann gave 2000 on 2024-03-02, after 1000 on 2024-01-05. Confirm the earlier value no longer holds."

Given that accepted event added to the ledger and a "resolved" event for discrepancy_id("superseded", <the claim's key>)
  (actor "person:liam", value "1500", fingerprint "1000|2000", at "2026-12-20T12:00:00Z")
When detect is called with now "2026-12-20T13:00:00Z", said S and the same names
Then the claim's current_value is "1500" (a value resolved on a superseded item counts)
And the superseded discrepancy has status "resolved"

Given also a run r3 for "c" (hash "hc", pass 1, started_at "2026-12-21T09:00:00Z") with
    o3 (r3, message_id "c1"): attribute project "Alpha" attribute "cost" value "2500",
  current also mapping "c" to "hc", and said S plus {"c": {"c1": ["2024-05-01T10:00:00Z", "time", "pA"]}}
When detect is called with now "2026-12-21T10:00:00Z"
Then the claim gives a ("value_conflict", "open") discrepancy with suggested_check
  "You resolved this to 1500 on 2026-12-20. A newer statement on 2024-05-01 says 2500."
And the claim's current_value is still "1500"

Given that opened event added and a "resolved" event for discrepancy_id("value_conflict", <the claim's key>)
  (value "2500", at "2026-12-21T12:00:00Z")
When detect is called with now "2026-12-21T13:00:00Z"
Then the claim's current_value is "2500" (both items carry a resolved value, and the latest wins)
And no discrepancy is an open value_conflict for the claim

Given instead of the superseded resolution, a "resolved" event for discrepancy_id("low_support", <the claim's key>)
  (value "1200", at "2026-12-20T12:00:00Z")
When detect is called with now "2026-12-20T13:00:00Z", said S and the same names
Then the claim's current_value is "1200"
```
