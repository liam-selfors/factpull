# AC-DISC2-017

Covers: R-DISC2-006
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with pass-1 runs, model "m", prompt_version "p":
    r1 for "a" (hash "ha", started_at "2026-12-20T10:00:00Z") and r2 for "b" (hash "hb", started_at "2026-12-20T10:00:00Z"),
  and observations (claim_key from fact-ledger claim_key, evidence quote "q", confidence 0.9):
    o1 (r1, message_id "a1"): attribute project "Alpha" attribute "cost" value "1000";
    o2 (r2, message_id "b1"): attribute project "Alpha" attribute "cost" value "2000"
  and current {"a": "ha", "b": "hb"}, and said S1 = {"a": {"a1": ["2024-03-04T10:00:00Z", "time"]},
    "b": {"b1": ["2024-03-04T10:00:00Z", "time"]}}
When detect(ledger, current, now="2026-12-20T11:00:00Z", said=S1) is called
Then the claim gives a ("value_conflict", "open") discrepancy with fingerprint "1000|2000"

Given that opened event added to the ledger and a "resolved" event for it (actor "person:reviewer", value "1000",
  fingerprint "1000|2000", at "2026-12-20T12:00:00Z")
When detect is called with now "2026-12-20T13:00:00Z" and said S1
Then the value_conflict has status "resolved", the claim's current_value is "1000" and new_events is empty

Given also a run r3 for "c" (hash "hc", pass 1, started_at "2026-12-21T09:00:00Z") with
    o3 (r3, message_id "c1"): attribute project "Alpha" attribute "cost" value "2500",
  current also mapping "c" to "hc", and said S2 = S1 plus {"c": {"c1": ["2024-05-01T10:00:00Z", "time"]}}
When detect is called with now "2026-12-21T10:00:00Z" and said S2
Then the value_conflict has status "open" and new_events holds exactly one "reopened" event for it, with fingerprint
  "1000|2000|2500|after " + o3's observation_id
And the claim's current_value is still "1000" (the person's value stays until someone decides)
And its suggested_check is "You resolved this to 1000 on 2026-12-20. A newer statement on 2024-05-01 says 2500."
And no superseded discrepancy is made for the claim

Given instead o3 with value "1000" (it agrees with the resolution)
When detect is called with now "2026-12-21T10:00:00Z" and said S2
Then no discrepancy is an open value_conflict for the claim, new_events holds no "reopened" event, and the claim's
  current_value is "1000"

Given instead o3 with message_id "c1" and said S1 (so o3 is undated)
When detect is called with now "2026-12-21T10:00:00Z"
Then the value_conflict is reopened only because its values changed, as before: new_events holds one "reopened"
  event for it with fingerprint "1000|2000|2500" (no "after" part)
And the claim's current_value is "1000" (the newest dated value: "a" and "b" tie at the same time, "1000" is the smaller)
And its suggested_check starts "Values differ: 1000 / 2000 / 2500."
And it ends "(c has no date)"

Given the reopened ledger above with that "reopened" event added and a second "resolved" event (value "2500",
  fingerprint "1000|2000|2500|after " + o3's observation_id, at "2026-12-21T12:00:00Z")
When detect is called with now "2026-12-21T13:00:00Z" and said S2
Then no discrepancy is a value_conflict for the claim (the newest value now agrees with the resolution, and nothing
  newer has come since it), new_events holds no "opened" or "reopened" event for it, and the claim's current_value is
  "2500"

Given only o1 and o2 with said {"a": {"a1": ["2024-03-04T10:00:00Z", "time"]}, "b": {"b1": ["2024-05-01T10:00:00Z", "time"]}}
  (a change over time, so no value_conflict is detected) and one event: "resolved" for
  discrepancy_id("value_conflict", <the claim's key>) (actor "person:liam", value "1500", fingerprint None,
  at "2026-12-20T12:00:00Z")
When detect is called with now "2026-12-20T13:00:00Z"
Then the claim's current_value is "1500" (the person's value stands though no conflict is detected now)
And new_events holds no event for that discrepancy id
```
