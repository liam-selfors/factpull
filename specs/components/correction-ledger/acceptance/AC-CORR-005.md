# AC-CORR-005

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given the ledger, current and record C of AC-CORR-002, without ob2,
  and a second record D in force with the same target (its keys in another order), actor "person:bo",
  value "1200", correction_id "x2", and an earlier observation o0 (ra, message_id "m0", claim_id "c1") of contract
  "Alder" attribute "price" first in the ledger
When apply is called with C and D
Then neither applies, ob is unchanged, both statuses are "disputed", and disputes is one entry (one group, though the
  targets' keys came in different orders) [{"claim_key": "attribute|contract|alder|value" (from b.eml's observation,
  not o0's), "source_id": "b.eml", "corrections": [{"correction_id": "x1", "actor": "person:liam",
  "at": "2026-12-26T10:00:00Z", "note": "per invoice", "value": "1000"}, {"correction_id": "x2", "actor": "person:bo",
  "at": <D's at>, "note": <D's note>, "value": "1200"}]}]

Given instead C with verb "not_a_fact" and value None
Then the observations are oa only, and notes maps the claim key to "not a fact: x1"

Given instead a record M in force: verb "missing", value "1500", actor "person:liam", correction_id "x3", target
  {"kind": "missing", "source_id": "a.eml", "message_id": "m1", "quote": "and 1,500 for phase two",
  "entity_type": "contract", "entity_name": "Alder", "attribute": "phase_two_value"}
Then runs ends with a run "correction:x3" of kind "correction" for "a.eml" with content_hash "ha", model "person:liam",
  prompt_version "correction", pass_no 1, output_digest "x3" and started_at M's at, observations end
  with "correction:x3" (claim_key "attribute|contract|alder|phase_two_value", value "1500", entered_by "person:liam"),
  and M's status is "applied"
```
