# AC-CLINK-006

Covers: R-CLINK-001
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with no events, runs (kind "extraction", content_hash "h", started_at
    "2026-12-20T10:00:00Z") ra1 and ra2 for "a.eml" (pass_no 1 and 2) and rb1 for "b.eml" (pass_no 1), and attribute
    observations, all with claim_key "K" (matching joined them), each an fp-records to_dict attribute fact with value
    "1" and evidence source_id its run's source, given as (observation_id, run, message_id, claim_id, raw_claim_key,
    entity_type, quote):
    o1 (ra1, "m1", "c1", "attribute|contract|alder|value", "contract", "Alder is 1.");
    o2 (ra2, "m1", "c7", "attribute|project|alder|value", "project", "Alder: 1") (pass 2's reading of o1's sentence);
    o3 (rb1, "m9", "c2", "attribute|project|alder|value", "project", "Alder is 1.");
    o4 (rb1, "m9", "c8", "attribute|contract|alder|value", "contract", "Alder is 1.") (another reading of o3's)
And D(id, verb, x, y), a correction-ledger record in force: correction_id id, at "2026-12-26T10:00:00Z", action
    "corrected", actor "person:ann", note "n", value None, target {"kind": "link", "source_id": "a.eml", "claims":
    sorted([x, y]), "labels": ["", ""]}
And run_ids are the runs' names, each run with model "m", prompt_version "p" and output_digest "d", and each fact is of
    entity_name "Alder", attribute "value", entity_type as given, evidence location start 0 end 1, confidence 0.9
When link(<it>, [D("x1", "different", "c1", "c2")]) is called
Then o1 and o2 have claim_key "K|not:c2" and o3 and o4 "K|not:c1" (each reading goes with the named ID that shares its
  message, not with its wording: o2 is worded as c2 is, o4 as c1 is)

Given instead o3's message_id is "m1" and its run ra1, and o4's message_id "m1" and its run ra2 (one sentence of a.eml
  that names two things, and both named IDs share its message)
When the same call is made
Then o1 has "K|not:c2", o3 "K|not:c1", and o2 and o4, which share the message with both, follow their wording: o2
  "K|not:c1" (worded as c2) and o4 "K|not:c2" (worded as c1)
```
