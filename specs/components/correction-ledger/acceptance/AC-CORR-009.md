# AC-CORR-009

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given a directory d whose runs.jsonl (fact-ledger form) holds runs r1 and r2 for "b.eml" (content_hash "hb", kind
  "extraction", model "m", prompt_version "p", started_at "2026-12-20T10:00:00Z", pass_no 1 and 2),
  and whose corrections.jsonl holds one record: correction_id "x1", at "2026-12-26T10:00:00Z", action "corrected", actor
  "person:ann", verb "source_wrong", value "Jane Smith", note 'she said "yes"', target {"kind": "statement", "source_id":
  "b.eml", "message_id": "m2", "quote": "Alder is owned by Bo.", "stated_value": "Bo", "entity_name": "Alder",
  "attribute": "owner", "entity_type": None}
And observation rows (dicts by the observation table's columns; kind "attribute", source_id "b.eml", message_id "m2",
  quote "Alder is owned by Bo.", claim_key "K", entity_type "contract", other columns None unless given):
  c1 (run r1, entity_name "Alder", attribute "owner", value "Jane Smith", stated_value "Bo", correction_id "x1") and
  o2 (run r2, entity_name "Alder contract", attribute "owned_by", value "bo")
When uncovered(d, rows, {"b.eml": "hb"}) is called
Then it returns one dict, whose command is, with Python's shlex.quote,
  "factpull correct --id o2 " + shlex.quote("Jane Smith") + " --source-wrong --note " + shlex.quote('she said "yes"')
And shlex.split(<that command>) is ["factpull", "correct", "--id", "o2", "Jane Smith", "--source-wrong", "--note",
  'she said "yes"']
```
