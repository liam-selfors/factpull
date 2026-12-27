# AC-CORR-006

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given a directory d whose runs.jsonl (fact-ledger form) holds runs rb1 and rb2 for "b.eml" (content_hash "hb", kind
  "extraction", model "m", prompt_version "p", started_at "2026-12-20T10:00:00Z", pass_no 1 and 2) and an older run
  rbx for "b.eml" (content_hash "hx", the same otherwise), and whose corrections.jsonl holds record C: correction_id
  "x1", action "corrected", actor "person:liam", at "2026-12-26T10:00:00Z", note "per invoice", verb "source_wrong",
  value "1000", and a statement target for "b.eml", message "m2", quote "Alder is 10,000.", name "Alder", attribute
  "value", stated_value "10,000"
And observation rows (dicts by the observation table's columns; kind "attribute", source_id "b.eml", message_id "m2",
  quote "Alder is 10,000.", claim_key "K", other columns None unless given):
  c1 (run rb1, entity_type "contract", entity_name "Alder", attribute "value", value "1000", stated_value "10,000",
    correction_id "x1");
  o2 (run rb2, entity_type "contract", entity_name "Alder contract", attribute "contract_value", value "10,000");
  o3 (run rb2, the same as o2 but claim_key "K2");
  o4 (run rb2, the same as o2 but value "7");
  ox (run rbx, the same as o2)
When uncovered(d, rows, {"b.eml": "hb"}) is called
Then it returns one dict: {"correction_id": "x1", "observation_id": "o2", "source_id": "b.eml", "entity_type":
  "contract", "entity_name": "Alder contract", "attribute": "contract_value", "value": "10,000", "message":
  'correction x1 doesn\'t cover it: another reading in the same message states 10,000: contract "Alder contract"
  contract_value. Run: factpull correct --id o2 1000 --source-wrong --note "per invoice"', "command":
  'factpull correct --id o2 1000 --source-wrong --note "per invoice"'}, and then one for o3 (another claim, from the
  same words), and none for o4 (another value) or ox (not current)
When a row o5, the same as o2 but with quote "Alder contract: 10000" and value "10000", is added after o4
Then it returns three dicts, for o2, o3 and o5 (o5 quotes the message otherwise, but has c1's claim key)
When corrections.jsonl also holds a "withdrawn" record for x1
Then uncovered returns []
When C's verb is "not_a_fact" and its value None instead
Then the command is 'factpull correct --id o2 --not-a-fact --note "per invoice"'
```
