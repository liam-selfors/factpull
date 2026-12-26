# AC-CORR-007

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with runs (kind "extraction", model "m", prompt_version "p", started_at
    "2026-12-20T10:00:00Z", content_hash "hb", source "b.docx") r1 (pass_no 1) and r2 (pass_no 2),
  and attribute observations of entity_name "Alder", attribute "value", value "10,000" (claim_key from fact-ledger
    claim_key, confidence 0.9), given as (observation_id, run, message_id, entity_type, quote):
    o1 (r1, "b.docx#4", "contract", "The Alder contract is 10,000."),
    o2 (r2, "b.docx#4", "project", "Alder contract is 10,000"),
    o3 (r1, "b.docx#9", "contract", "Still 10,000 as far as I know.")
  and current {"b.docx": "hb"}
And a record C, in force: correction_id "x1", at "2026-12-26T10:00:00Z", action "corrected", actor "person:liam", note
  "per invoice", verb "source_wrong", value "1,000", target {"kind": "statement", "source_id": "b.docx", "message_id":
  "b.docx#4", "quote": "The Alder contract is 10,000.", "stated_value": "10,000", "entity_name": "Alder", "attribute":
  "value", "entity_type": None}
When apply(ledger, current, [C]) is called
Then o1 and o2 have fact value "1,000" (as the person wrote it), stated_value "10,000" and correction_id "x1", o3 is
  unchanged, and the one status row has status "applied" and reason None

Given instead C's target quote "The contract with Alder is 10,000." (no reading quotes the sentence that way now)
When apply is called
Then o1 and o2 are corrected, o3 is unchanged, and the status is "applied" with reason "quote_changed"

Given instead C's target message_id "b.docx#3" and its first quote (a paragraph was added above it)
When apply is called
Then o1 alone is corrected, and the status is "applied" with reason "message_changed"

Given that target, plus an observation o4 (r1, "b.docx#3", "contract", "Alder is 12,000.") with value "12,000"
When apply is called
Then no observation is changed and the status is "not_applied" with reason "source_now_states 12000"
```
