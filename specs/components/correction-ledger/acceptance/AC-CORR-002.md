# AC-CORR-002

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with runs ra (source "a.eml", content_hash "ha") and rb (source "b.eml", content_hash "hb"),
  and observations (claim_key from fact-ledger claim_key, quote as given, confidence 0.9):
    oa (ra, message_id "m1", claim_id "c0"): attribute contract "Alder" attribute "value" value "1000", quote "Alder is 1,000.";
    ob (rb, message_id "m2", claim_id "c1"): the same with value "10000", quote "The Alder contract is 10,000."
    oc (rb, message_id "m2", claim_id "c2"): attribute contract "Alder" attribute "deposit" value "10000", quote
      "The Alder contract is 10,000.";
    od (rb, message_id "m3", claim_id "c1"): attribute contract "Alder" attribute "value" value "10000", quote
      "Still 10,000 as far as I know."
  and current {"a.eml": "ha", "b.eml": "hb"}
And a record C, in force: verb "source_wrong", value "1000", actor "person:liam", at "2026-12-26T10:00:00Z", note
  "per invoice", target {"kind": "statement", "source_id": "b.eml", "claim_id": "c1", "message_id": "m2",
  "stated_value": "10000", "quote": "The Alder contract is 10,000."}, correction_id "x1"
When apply(ledger, current, [C]) is called
Then its observations are oa, a copy of ob whose fact value is "1000", stated_value "10000" and correction_id "x1", and
  oc and od unchanged (only the named statement changes: oc is another claim, od another message)
And its statuses are [status_row(C, "applied", None)] and its notes are {"attribute|contract|alder|value": "source corrected: x1"}

Given instead ob's value "1000" (the file was fixed)
Then apply gives C the status "not_applied" with reason "source_now_agrees", and ob unchanged
Given instead ob's value "12000"
Then the reason is "source_now_states 12000"
Given instead no ob
Then the reason is "statement_gone"
Given instead C followed by a "withdrawn" record for x1
Then ob is unchanged and C's status is "withdrawn"

Given C and a second record D in force with the same target (its keys in another order), actor "person:bo",
  value "1200", correction_id "x2", and an earlier observation o0 (ra, message_id "m0", claim_id "c1") of contract
  "Alder" attribute "price" first in the ledger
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
Then runs ends with a run "correction:x3" of kind "correction" for "a.eml" with content_hash "ha", observations end
  with "correction:x3" (claim_key "attribute|contract|alder|phase_two_value", value "1500", entered_by "person:liam"),
  and M's status is "applied"
```
