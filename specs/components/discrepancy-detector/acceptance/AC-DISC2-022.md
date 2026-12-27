# AC-DISC2-022

Covers: R-DISC2-008
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with pass-1 runs, model "m", prompt_version "p", started_at "2026-12-20T10:00:00Z":
    ra for "a.eml" (hash "ha"), rb for "b.eml" (hash "hb") and rc for "c.eml" (hash "hc"),
  and observations (claim_key from fact-ledger claim_key, evidence quote "q", confidence 0.9):
    oa (ra, message_id "m1"): attribute contract "Alder" attribute "value" value "1,000";
    ob (rb, message_id "m2"): attribute contract "Alder" attribute "value" value "10,000";
    oc (rc, message_id "m3"): attribute contract "Brook" attribute "value" value "2,500";
    od (rc, message_id "m4"): attribute contract "Brook" attribute "value" value "2500"
  and current {"a.eml": "ha", "b.eml": "hb", "c.eml": "hc"},
  and said {"a.eml": {"m1": ["2026-01-05T09:00:00Z", "time", "ann"]}, "b.eml": {"m2": ["2026-01-07T09:00:00Z", "time", "bo"]},
    "c.eml": {"m3": ["2026-01-08T09:00:00Z", "time", "cy"], "m4": ["2026-01-09T09:00:00Z", "time", "di"]}}
When detect is called with now "2026-12-20T11:00:00Z"
Then the Alder claim has values ["1000", "10000"] and current_value "10000", and gives an open value_conflict V
  with values ["1000", "10000"]
And the Brook claim has one value "2500" and gives no value_conflict

Given the ledger's events are, instead, an "opened" event for V's id at "2026-12-20T10:05:00Z" and a "resolved" event
  for V's id at "2026-12-20T10:10:00Z" by "person:liam" with value "1,000" and fingerprint "1,000|10,000"
  (as an earlier release saved them)
When detect is called with now "2026-12-20T11:00:00Z"
Then V has status "resolved", new_events holds no event for V's id, and the Alder claim's current_value is "1,000"
When the same is done with that fingerprint "10,000|1,000"
Then V has status "resolved" and new_events holds no event for V's id
When the same is done with that fingerprint "1,000|12,000"
Then new_events holds one "reopened" event for V's id
When the same is done with oa's value "1000", ob's value "5000" and that fingerprint "1,000|1000|5000", plus an
  observation of oa's run (message_id "m1") with value "1,000"
Then V has status "resolved" and new_events holds no event for V's id

Given instead ob's value is "1000" and the two events have fingerprint "1,000|1000" (a conflict resolved only because
  of the spelling)
When detect is called with now "2026-12-20T11:00:00Z"
Then no discrepancy has V's id, new_events holds no event for V's id, and the Alder claim's current_value is "1,000"

Given instead oa's value is "a|b", ob's value is "c", and the two events have fingerprint "a|b|c"
When detect is called with now "2026-12-20T11:00:00Z"
Then V has status "resolved" and new_events holds no event for V's id

Given those two events (fingerprint "1,000|10,000"), plus a run re for "e.eml" (hash "he", started_at
    "2026-12-20T10:30:00Z") with observation oe (message_id "m5"): attribute contract "Alder" attribute "value"
    value "1000", said {"m5": ["2026-02-01T09:00:00Z", "time", "eve"]}, and current with "e.eml": "he"
When detect is called with now "2026-12-20T11:00:00Z"
Then new_events holds no "reopened" event for V's id (oe states the resolved value, written another way)
When oe's value is "1,200" instead
Then new_events holds one "reopened" event for V's id whose fingerprint ends with "|after " + oe's observation_id
```
