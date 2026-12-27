# AC-DISC2-024

Covers: R-DISC2-007
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with pass-1 runs (kind "extraction", model "m", prompt_version "p", started_at
    "2026-12-20T10:00:00Z") ra for "a.eml" (hash "ha") and rb for "b.eml" (hash "hb"),
  and observations (claim_key from fact-ledger claim_key, evidence quote "q", confidence 0.9):
    oa (ra, message_id "m1"): attribute contract "Alder" attribute "value" value "1000";
    ob (rb, message_id "m2"): attribute contract "Brook" attribute "value" value "500"
And disputes D = [{"claim_key": "attribute|contract|brook|value", "source_id": "b.eml", "corrections": [
    {"correction_id": "x1", "actor": "person:ann", "at": "2026-04-20T09:00:00Z", "note": "invoice", "value": "50"},
    {"correction_id": "x2", "actor": "person:bo", "at": "2026-04-22T09:00:00Z", "note": "memo", "value": None}]}]
When detect(ledger, {"a.eml": "ha", "b.eml": "hb"}, now="2026-12-20T11:00:00Z", disputes=D) is called
Then it gives one "correction_conflict" discrepancy, whose claim_key is "attribute|contract|brook|value", values
  ["50", "not a fact"] and observation_ids [ob's id]
When detect(ledger, {"a.eml": "ha"}, now="2026-12-20T11:00:00Z", disputes=D) is called (b.eml was removed)
Then no discrepancy is a "correction_conflict", since the claim is not one of this detection's claims, and new_events
  is []
```
