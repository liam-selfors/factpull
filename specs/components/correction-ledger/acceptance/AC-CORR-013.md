# AC-CORR-013

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given a directory d whose runs.jsonl (fact-ledger form) holds runs rb1 and rb2 for "b.eml" (content_hash "hb", kind
  "extraction", model "m", prompt_version "p", output_digest "d", started_at "2026-12-20T10:00:00Z", pass_no 1 and 2),
  and whose corrections.jsonl holds record C: correction_id "x1", action "corrected", actor "person:liam", at
  "2026-12-26T10:00:00Z", note "n", verb "source_wrong", value "1000", target {"kind": "statement", "source_id":
  "b.eml", "message_id": "m2", "quote": "the Alder contract is worth 10,000", "stated_value": "10,000",
  "entity_name": "Alder contract", "attribute": "value", "entity_type": None}
And observation rows (dicts by the observation table's columns; kind "attribute", source_id "b.eml", message_id "m2",
  entity_type "contract", entity_name "Alder contract", other columns None unless given), as (observation_id, run_id,
  claim_key, attribute, value, quote, location, stated_value, correction_id):
  ("c1", "rb1", "K", "value", "1000", "the Alder contract is worth 10,000", "chars 40-74", "10,000", "x1");
  ("u1", "rb2", "K2", "contract_value", "10,000", "the Alder contract is worth 10,000", "chars 40-74", None, None)
    (another attribute read from the same sentence, which matching did not join);
  ("u2", "rb2", "K3", "deposit", "10,000", "A deposit of 10,000 is due.", "chars 80-107", None, None)
    (the same number in another sentence);
  ("u3", "rb2", "K4", "worth", "10000", "Alder  contract is worth 10,000", "chars 44-74", None, None)
    (a shorter quote of the same sentence, spaced otherwise);
  ("u4", "rb2", "K5", "price", "10,000", "worth 10,000 in all", None, None, None)
    (a quote that overlaps but neither contains the other, and no location);
  ("u5", "rb2", "K6", "amount", "10,000", "10,000", "chars 68-74", None, None)
    (a location inside c1's)
When uncovered(d, rows, {"b.eml": "hb"}) is called
Then it returns dicts for u1, u3 and u5, in that order, each with correction_id "x1", and none for u2 or u4
And u1's message is 'correction x1 doesn\'t cover it: another reading in the same message states 10,000: contract
  "Alder contract" contract_value. Run: factpull correct --id u1 1000 --source-wrong --note "n"'
```
