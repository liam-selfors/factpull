# AC-CORR-002

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with runs (kind "extraction", model "m", prompt_version "p", started_at
    "2026-12-20T10:00:00Z") ra (source "a.eml", content_hash "ha", pass_no 1), rb (source "b.eml", content_hash "hb",
    pass_no 1) and rb2 (source "b.eml", content_hash "hb", pass_no 2),
  and observations (claim_key from fact-ledger claim_key, quote as given, confidence 0.9):
    oa (ra, message_id "m1", claim_id "c0"): attribute contract "Alder" attribute "value" value "1000", quote "Alder is 1,000.";
    ob (rb, message_id "m2", claim_id "c1"): the same with value "10000", quote "The Alder contract is 10,000."
    oc (rb, message_id "m2", claim_id "c2"): attribute contract "Alder" attribute "deposit" value "10000", quote
      "The Alder contract is 10,000.";
    od (rb, message_id "m3", claim_id "c1"): attribute contract "Alder" attribute "value" value "10000", quote
      "Still 10,000 as far as I know.";
    ob2 (rb2, message_id "m2", claim_id "c9"): attribute project "alder" attribute "Value" value "10000", quote
      "The Alder contract is 10,000." (the second pass read the same sentence with another type)
  and current {"a.eml": "ha", "b.eml": "hb"}
And a record C, in force: verb "source_wrong", value "1000", actor "person:liam", at "2026-12-26T10:00:00Z", note
  "per invoice", target {"kind": "statement", "source_id": "b.eml", "message_id": "m2", "quote":
  "The Alder contract is 10,000.", "stated_value": "10000", "entity_name": "Alder", "attribute": "value",
  "entity_type": None}, correction_id "x1"
When apply(ledger, current, [C]) is called
Then its observations are oa, a copy of ob whose fact value is "1000", stated_value "10000" and correction_id "x1",
  oc and od unchanged (oc is another attribute, od another message), and a copy of ob2 with value "1000",
  stated_value "10000" and correction_id "x1" (every pass's reading of the sentence is corrected)
And with C's target entity_type "contract" instead, ob is corrected and ob2 is unchanged
And its statuses are [status_row(C, "applied", None)] and its notes are {"attribute|contract|alder|value": "source corrected: x1",
  "attribute|project|alder|value": "source corrected: x1"} (ob2's claim key names a project)

Given instead ob's and ob2's value "1000" and quote "The Alder contract is 1,000." (the file was fixed)
Then apply gives C the status "not_applied" with reason "source_now_agrees", and ob unchanged
Given instead ob's and ob2's value "12000"
Then the reason is "source_now_states 12000"
Given instead neither ob nor ob2
Then the reason is "statement_gone"
Given instead C followed by a "withdrawn" record for x1
Then ob is unchanged and C's status is "withdrawn"
```
