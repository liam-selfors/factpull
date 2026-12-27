# AC-DISC2-025

Covers: R-DISC2-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with runs for "a.eml" (hash "ha", model "m", prompt_version "p", kind "extraction",
    started_at "2026-12-20T10:00:00Z"): r1 with pass_no 1 and r2 with pass_no 2,
  and a run "correction:x3" of kind "correction" for "a.eml" (hash "ha", model "correction", prompt_version
    "correction", pass_no 1, started_at "2026-12-20T10:30:00Z"),
  and observations (message_id "m1", evidence quote "q", confidence 0.9 for r1 and r2 and 1.0 for the correction run,
    claim_key from fact-ledger claim_key):
    o1 (r1) and o2 (r2): attribute project "Lighthouse" attribute "budget" value "48000";
    o3 (r1): attribute project "Lighthouse" attribute "deadline" value "2027-03-31";
    o4 (r1): attribute project "Lighthouse" attribute "owner" value "Mina";
    o5 (correction:x3, entered_by "person:ann"): attribute project "Lighthouse" attribute "owner" value "Mina";
    o6 (correction:x3, entered_by "person:ann"): attribute project "Lighthouse" attribute "sponsor" value "Dana"
  and current {"a.eml": "ha"}, with no said times
When detect is called with now "2026-12-20T11:00:00Z"
Then the claim "attribute|project|lighthouse|deadline" (support 1, runs 2, entered 0) gives an "unstable" discrepancy
And the claim "attribute|project|lighthouse|sponsor" has support 1, runs 2 and entered 1, and gives no discrepancy
And the claim "attribute|project|lighthouse|owner" (found by r1 only, and entered by a person) has runs 2 and entered 1,
  and gives no "unstable" discrepancy
And the claim "attribute|project|lighthouse|budget" gives no discrepancy
```
