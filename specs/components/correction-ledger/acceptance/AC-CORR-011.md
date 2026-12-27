# AC-CORR-011

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with no events, runs (kind "extraction", model "m", prompt_version "p", started_at
    "2026-12-20T10:00:00Z", content_hash "hb", source "b.docx") r1 (pass_no 1) and r2 (pass_no 2),
  and attribute observations of entity_name "Alder", attribute "value", value "10,000" (fp-records to_dict facts with
    evidence source_id "b.docx", location start 0 end 1, confidence 0.9; claim_key fact-ledger claim_key of the fact),
    claim_id "c1", given as (observation_id, run, message_id, entity_type, quote), and runs' run_id their names and
    output_digest "d":
    o1 (r1, "b.docx#4", "contract", "The Alder contract is 10,000.");
    o2 (r2, "b.docx#4", "contract", "The Alder contract is 10,000.");
    o3 (r1, "b.docx#9", "contract", "Still 10,000 as far as I know.")
  and current {"b.docx": "hb"}
And a record C in force: correction_id "x1", at "2026-12-26T10:00:00Z", action "corrected", actor "person:ann", note
  "per invoice", verb "source_wrong", value "1,000", target {"kind": "statement", "source_id": "b.docx", "message_id":
  "b.docx#3", "quote": "The Alder contract is 10,000.", "stated_value": "10,000", "entity_name": "Alder", "attribute":
  "value", "entity_type": None} (made before a paragraph was added above, so it applies with reason "message_changed")
And a record C2 in force, the same person's after a sheet was applied again: C's fields but correction_id "x2", at
  "2026-12-27T10:00:00Z", value "1000", and target message_id "b.docx#4"
When apply(ledger, current, [C, C2]) is called
Then the status rows are, in order, x1 "applied" with reason "message_changed" and x2 "applied" with reason None,
  disputes is [], o1 and o2 have fact value "1,000" (C's value, the first of the two that agree), stated_value
  "10,000" and correction_id "x1", o3 is unchanged, and notes maps o1's claim_key to "source corrected: x1"
And canonical(normalize(<fact value>)) of every observation equals that of the result of apply(ledger, current, [C2])
  (a second correction that agrees changes no value in any table)
```
