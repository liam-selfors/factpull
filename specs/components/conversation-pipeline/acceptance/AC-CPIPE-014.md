# AC-CPIPE-014

Covers: R-CPIPE-008
Kind: generated-test

```gherkin
Given the source, stub call and temporary directory d of AC-CPIPE-012, built once as in AC-CPIPE-013's first call
  (now "2026-12-20T11:00:00Z")
And d/"led"/"corrections.jsonl" then holds one correction-ledger record: correction_id "x1", at
  "2026-12-20T12:00:00Z", action "corrected", actor "person:liam", note "invoice", verb "source_wrong", value "1800",
  target {"kind": "statement", "source_id": "sources/box.mbox", "message_id": <the message_id of the observation in
  d/"led"/"observations.jsonl" whose fact value is "2000">, "quote": <that observation's evidence quote>,
  "stated_value": "2000", "entity_name": <its fact's entity_name>, "attribute": <its fact's attribute>,
  "entity_type": None}
When build_conversations is called again the same way with now "2026-12-20T13:00:00Z"
Then the "project" batch's cost cell is "1800", and its provenance row has source_id "sources/box.mbox", quote
  "Project Alpha costs 2000 dollars" and a location ending "; corrected x1 by person:liam at 2026-12-20T12:00:00Z"

Given a "withdrawn" record for x1 (at "2026-12-20T14:00:00Z", the same fields otherwise) is then appended
When build_conversations is called again with now "2026-12-20T15:00:00Z"
Then the cost cell is "2000" and its provenance row's location does not contain "corrected"
```
