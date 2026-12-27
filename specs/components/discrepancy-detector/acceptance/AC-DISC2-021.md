# AC-DISC2-021

Covers: R-DISC2-007
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with pass-1 runs, model "m", prompt_version "p", started_at "2026-12-20T10:00:00Z":
    ra for "a.eml" (hash "ha") and rb for "b.eml" (hash "hb"),
  and observations (claim_key from fact-ledger claim_key, evidence quote "q", confidence 0.9):
    oa (ra, message_id "m1"): attribute contract "Alder" attribute "value" value "1000";
    ob (rb, message_id "m2"): attribute contract "Alder" attribute "value" value "10000"
  and current {"a.eml": "ha", "b.eml": "hb"}, with no said times
When detect is called with now "2026-12-20T11:00:00Z"
Then the claim gives a ("value_conflict", "open") discrepancy V
Given V's opened event added to the ledger, and ob's value "1000" (as a correction leaves it)
When detect is called with now "2026-12-20T12:00:00Z" and closing_notes {"attribute|contract|alder|value":
    "source corrected: x1"}
Then new_events holds one "closed" event for V's id whose note is "source corrected: x1"
When the same is done with closing_notes None
Then that event's note is "no longer observed"
When it is done with ob's fact typed project ("attribute|project|alder|value") but its claim_key still
  "attribute|contract|alder|value" (as claim matching leaves it), and closing_notes {"attribute|project|alder|value":
  "source corrected: x1"}
Then that event's note is "source corrected: x1"

Given the first ledger, and disputes [{"claim_key": "attribute|contract|alder|value", "source_id": "b.eml",
    "corrections": [{"correction_id": "x1", "actor": "person:ann", "at": "2026-04-20T09:00:00Z", "note": "invoice",
    "value": "1000"}, {"correction_id": "x2", "actor": "person:bo", "at": "2026-04-22T09:00:00Z", "note": None,
    "value": "1200"}]}]
When detect is called
Then it gives an open "correction_conflict" discrepancy with id discrepancy_id("correction_conflict",
  "attribute|contract|alder|value||x1|x2"), values ["1000", "1200"], source_ids ["b.eml"], observation_ids [ob's id]
  and suggested_check "person:ann corrected this to 1000 on 2026-04-20 (invoice); person:bo corrected this to 1200 on
  2026-04-22. Settle it: withdraw one with factpull correct --withdraw ID."

Given the first ledger plus a run "correction:x3" of kind "correction" for "a.eml" (hash "ha", model None, prompt_version
    None, started_at "2026-12-20T10:30:00Z") with one observation (message_id "m1", entered_by "person:liam"):
    attribute contract "Alder" attribute "phase_two_value" value "1500"
When detect is called
Then the claim "attribute|contract|alder|phase_two_value" has support 1, runs 1 and entered 1
And the claim "attribute|contract|alder|value" has runs 2 and entered 0, and gives no "unstable" discrepancy
```
