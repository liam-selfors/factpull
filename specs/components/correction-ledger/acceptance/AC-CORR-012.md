# AC-CORR-012

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given a directory d whose runs.jsonl (fact-ledger form) holds runs rb1 and rb2 for "b.eml" (content_hash "hb", kind
  "extraction", model "m", prompt_version "p", started_at "2026-12-20T10:00:00Z", pass_no 1 and 2), and whose
  corrections.jsonl holds record C: correction_id "x1", action "corrected", actor "person:liam", at
  "2026-12-26T10:00:00Z", note "per invoice", verb "source_wrong", value "1000", target {"kind": "statement",
  "source_id": "b.eml", "message_id": "m2", "quote": "Alder is 10,000.", "stated_value": "10,000", "entity_name":
  "Alder", "attribute": "value", "entity_type": None}
And observation rows (dicts by the observation table's columns; kind "attribute", source_id "b.eml", entity_type
  "contract", claim_key "same|c1|c2" (a person joined two facts), other columns None unless given), as
  (observation_id, run_id, message_id, quote, entity_name, attribute, value, stated_value, correction_id):
  ("c1", "rb1", "m2", "Alder is 10,000.", "Alder", "value", "1000", "10,000", "x1");
  ("o2", "rb2", "m2", "Alder is 10,000.", "Alder contract", "contract_value", "10,000", None, None) (another reading of
    the corrected sentence);
  ("o9", "rb2", "m7", "Alder: 10,000", "Alder", "value", "10,000", None, None) (the other fact joined in, from another
    message)
When uncovered(d, rows, {"b.eml": "hb"}) is called
Then it returns one dict, whose correction_id is "x1" and observation_id "o2" (a join keeps the warning for the
  corrected sentence, and does not extend it to the other fact's statements)
```
