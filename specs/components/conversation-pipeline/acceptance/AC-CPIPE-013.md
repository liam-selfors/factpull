# AC-CPIPE-013

Covers: R-CPIPE-008
Kind: generated-test

```gherkin
Given the source, stub call and temporary directory d of AC-CPIPE-012 (an mbox with the March message saying
  "Project Alpha costs 2000 dollars." before the January one saying "Project Alpha costs 1000 dollars.")
When build_conversations([source], model="m", call=stub, passes=1, ledger_dir=str(d/"led"), now="2026-12-20T11:00:00Z") is called
Then the result's "project" batch has one row, whose cost cell is "2000", and that cell's provenance row has
  source_id "sources/box.mbox" and quote "Project Alpha costs 2000 dollars"
And for every row of the result ledger's "claim" batch whose kind is "attribute", the typed batch named
  table_name(<its entity_type>) has a row whose name casefolds to its entity_name casefolded, and that row's cell for
  table_name(<its subject>) equals its current_value after discrepancy-detector canonical(fact-ledger normalize(cell))

Given d/"led"/"audit.jsonl" then gets one more line, a "resolved" event {"event_id": "e9", "at": "2026-12-20T12:00:00Z",
  "discrepancy_id": discrepancy-detector discrepancy_id("value_conflict", <the claim_key of that cost claim>),
  "action": "resolved", "actor": "person:liam", "note": "invoice", "value": "1500", "fingerprint": null}
When build_conversations is called again the same way with now "2026-12-20T13:00:00Z"
Then the "project" batch's cost cell is "1500" and its provenance row has source_id "factpull resolve",
  location "2026-12-20T12:00:00Z", quote "person:liam: invoice" and confidence 1.0
```
