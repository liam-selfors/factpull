# AC-CPIPE-018

Covers: R-CPIPE-008
Kind: generated-test

```gherkin
Given the source and stub call of AC-CPIPE-012: an mbox "sources/box.mbox" (content_hash "h") with a March message
  <m@x.org> saying "Project Alpha costs 2000 dollars." and a January message <j@x.org> saying "Project Alpha costs 1000
  dollars.", and a stub that returns one cost fact per match of "Project Alpha costs (\d+) dollars" in its prompt
And a temporary directory d whose d/"led"/"corrections.jsonl" holds one correction-ledger record: correction_id "x3",
  at "2026-12-20T10:30:00Z", action "corrected", actor "person:ann", note "seen", verb "missing", value "Dana",
  target {"kind": "missing", "source_id": "sources/box.mbox", "message_id": "<m@x.org>", "quote": "Project Alpha
  costs 2000 dollars.", "entity_type": "project", "entity_name": "Lighthouse", "attribute": "sponsor"}
When build_conversations([source], model="m", call=stub, passes=1, ledger_dir=str(d/"led"),
  now="2026-12-20T11:00:00Z") is called
Then the model's "project" entity type has a field "sponsor", the "project" batch has a row named "Lighthouse" whose
  sponsor cell is "Dana" and a row named "Project Alpha" whose sponsor cell is None, the Lighthouse sponsor cell's
  provenance row has source_id "sources/box.mbox", quote "Project Alpha costs 2000 dollars." and a location ending
  "; entered by person:ann at 2026-12-20T10:30:00Z (x3)", and the "fact" batch has a row whose entity_name is
  "Lighthouse"
And the ledger's corrections hold x3 with status "applied"

Given the source's March message instead says "Project Alpha costs 2500 dollars." (content_hash "h2"), so the quote is
  gone from it
When build_conversations is called again the same way with now "2026-12-20T12:00:00Z"
Then the ledger's corrections hold x3 with status "not_applied" and reason "statement_gone", no batch has a row named
  "Lighthouse", and the "project" entity type has no field "sponsor"

Given a "withdrawn" record for x3 (at "2026-12-20T13:00:00Z", the same fields otherwise) is appended, and the source
  as at first
When build_conversations is called again with now "2026-12-20T14:00:00Z"
Then no batch has a row named "Lighthouse", and the ledger's corrections hold x3 with status "withdrawn"
```
