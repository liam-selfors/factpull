# AC-CPIPE-018

Covers: R-CPIPE-008
Kind: generated-test

```gherkin
Given a source (types.SimpleNamespace) "sources/box.mbox" (application/mbox, content_hash "h") holding two messages from Ada:
    "From a@x.org Mon Mar  4 10:00:00 2024\nFrom: Ada <a@x.org>\nTo: Bo <b@x.org>\nSubject: Alpha\nMessage-ID: <m@x.org>\nDate: Mon, 4 Mar 2024 10:00:00 +0000\n\nProject Alpha costs 2000 dollars.\n\n"
    "From a@x.org Mon Jan 15 09:00:00 2024\nFrom: Ada <a@x.org>\nTo: Bo <b@x.org>\nSubject: Alpha budget\nMessage-ID: <j@x.org>\nDate: Mon, 15 Jan 2024 09:00:00 +0000\n\nProject Alpha costs 1000 dollars.\n",
  and a stub call that returns, for each match of "Project Alpha costs (\d+) dollars" in its prompt, in order,
    {"kind": "attribute", "entity_type": "project", "entity_name": "Project Alpha", "attribute": "cost", "value": <the
    number>, "value_type": "integer", "quote": <the match>, "confidence": 0.9}, as {"facts": [...]} when the schema
    requires "facts", and otherwise a dict with an empty list for each key the schema requires
And a temporary directory d whose d/"led"/"corrections.jsonl" holds one correction-ledger record: correction_id "x3",
  at "2026-12-20T10:30:00Z", action "corrected", actor "person:ann", note "seen", verb "missing", value "Dana",
  target {"kind": "missing", "source_id": "sources/box.mbox", "message_id": "<m@x.org>", "quote": "Project Alpha
  costs 2000 dollars.", "entity_type": "project", "entity_name": "Lighthouse", "attribute": "sponsor"}
When build_conversations([source], model="m", call=stub, passes=1, ledger_dir=str(d/"led"),
  now="2026-12-20T11:00:00Z") is called
Then (a batch "has a row named X" when it has a column "name" with a cell equal to X) the ledger's current maps the
  added claim's key to a current value "dana" (its only statement, the added one, with no discrepancy), the model's
  "project" entity type has a field "sponsor", the "project" batch has a row named "Lighthouse" whose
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
