# AC-CORR-008

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with one run rb (kind "extraction", model "m", prompt_version "p", started_at
    "2026-12-20T10:00:00Z", source "b.eml", content_hash "hb", pass_no 1)
  and one attribute observation ob (rb, message_id "m2", entity_type "contract", entity_name "Alder", attribute "value",
    value "10,000", quote "The Alder contract is 10,000.", claim_key "attribute|contract|alder|value"),
  and current {"b.eml": "hb"}
And records C and D, in force, both verb "source_wrong", action "corrected", target kind "statement", source_id "b.eml",
  message_id "m2", attribute "value":
  C: correction_id "x1", at "2026-12-26T10:00:00Z", actor "person:ann", note "invoice", value "1,000", its target with
    quote "The Alder contract is 10,000.", stated_value "10,000", entity_name "Alder", entity_type None;
  D: correction_id "x2", at "2026-12-27T10:00:00Z", actor "person:bo", note "amendment", value "1200", its target with
    quote "Alder contract is 10,000", stated_value "10000", entity_name "ALDER", entity_type "Contract"
When apply(ledger, current, [C, D]) is called
Then ob is unchanged, both statuses are "disputed", and disputes is [{"claim_key": "attribute|contract|alder|value",
  "source_id": "b.eml", "corrections": [{"correction_id": "x1", "actor": "person:ann", "at": "2026-12-26T10:00:00Z",
  "note": "invoice", "value": "1,000"}, {"correction_id": "x2", "actor": "person:bo", "at": "2026-12-27T10:00:00Z",
  "note": "amendment", "value": "1200"}]}] (the same statement, spelled two ways)

Given instead D's value "1000"
When apply(ledger, current, [C, D]) is called
Then ob has value "1,000" and correction_id "x1", both statuses are "applied", and disputes is []

Given instead the first C and D, with D's target entity_type None, and a ledger with no observations
When apply is called
Then both statuses are "disputed" and disputes is []
```
