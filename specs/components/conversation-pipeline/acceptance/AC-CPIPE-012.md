# AC-CPIPE-012

Covers: R-CPIPE-007
Kind: generated-test

```gherkin
Given a source (types.SimpleNamespace) "sources/box.mbox" (application/mbox, content_hash "h") holding two messages,
    both from Ada, the March one first and the January one after it:
    "From a@x.org Mon Mar  4 10:00:00 2024\nFrom: Ada <a@x.org>\nTo: Bo <b@x.org>\nSubject: Alpha\nMessage-ID: <m@x.org>\nDate: Mon, 4 Mar 2024 10:00:00 +0000\n\nProject Alpha costs 2000 dollars.\n\n"
    "From a@x.org Mon Jan 15 09:00:00 2024\nFrom: Ada <a@x.org>\nTo: Bo <b@x.org>\nSubject: Alpha budget\nMessage-ID: <j@x.org>\nDate: Mon, 15 Jan 2024 09:00:00 +0000\n\nProject Alpha costs 1000 dollars.\n",
  an empty temporary directory d, and a stub call that returns, for each match of "Project Alpha costs (\d+) dollars"
    in its prompt, in order, {"kind": "attribute", "entity_type": "project", "entity_name": "Project Alpha",
    "attribute": "cost", "value": <the number>, "value_type": "integer", "quote": <the match>, "confidence": 0.9},
    as {"facts": [...]} when the schema requires "facts", and otherwise a dict with an empty list for each key
    the schema requires (so party resolution's merge call gets {"groups": []})
When build_conversations([source], model="m", call=stub, passes=1, ledger_dir=str(d/"led"), now="2026-12-20T11:00:00Z") is called
Then the result ledger's "claim" batch row for "attribute|project|project alpha|cost" has current_value "2000"
And its ledger has open 0, and its "discrepancy" batch has one row, of kind "superseded", whose suggested_check is
  "Ada gave 2000 on 2024-03-04, after 1000 on 2024-01-15. Confirm the earlier value no longer holds."

Given instead the January message is from Bo: its first two lines are "From b@x.org Mon Jan 15 09:00:00 2024" and
  "From: Bo <b@x.org>", and its To line is "To: Ada <a@x.org>"
When build_conversations is called the same way with a new ledger directory
Then the claim row's current_value is still "2000", the ledger has open 1, and the "discrepancy" batch has one
  row, of kind "value_conflict", whose suggested_check starts "Different speakers give different values: 2000"
```
