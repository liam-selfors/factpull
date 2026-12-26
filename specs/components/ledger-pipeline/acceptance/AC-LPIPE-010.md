# AC-LPIPE-010

Covers: R-LPIPE-005
Kind: generated-test

```gherkin
Given fact dicts (fp-records to_dict form; evidence source_id "s", location start 0 end 1, quote "q", confidence 0.9; other fields None):
    t2 attribute decision "Case" attribute "thickness" value "2 cm"; t3 the same with value "3 cm";
    e1 entity decision "Case"
  and extractions x1 {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[e1, None], [t2, None]]}
    and x2 {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[t3, None]]}
  and a ledger directory d whose audit.jsonl already holds one event {"event_id": "e0", "at": "2026-12-09T10:00:00Z",
    "discrepancy_id": discrepancy-detector discrepancy_id("value_conflict", "attribute|decision|case|thickness"),
    "action": "resolved", "actor": "person:reviewer", "note": "checked", "value": "2.5 cm", "fingerprint": "2 cm|3 cm"}
When record_and_detect([x1, x2], {"s": "h"}, ledger_dir=d, model_name="m", now="2026-12-09T11:00:00Z") is called
Then its fact_claims is [["entity|decision|case", "attribute|decision|case|thickness"], ["attribute|decision|case|thickness"]]
And its current is {"attribute|decision|case|thickness": ["2.5 cm", {"actor": "person:reviewer",
  "at": "2026-12-09T10:00:00Z", "note": "checked"}]}

Given a new empty ledger directory e
When record_and_detect([x1, x2], {"s": "h"}, ledger_dir=e, model_name="m", now="2026-12-09T11:00:00Z") is called
Then its current maps "attribute|decision|case|thickness" to [<that claim's current_value in its "claim" batch>, None]

Given the ledger directory d of the first case with one more audit line, a "resolved" event for discrepancy-detector
  discrepancy_id("superseded", "attribute|decision|case|thickness") (actor "person:ann", note "invoice", value "3 cm",
  fingerprint None, at "2026-12-10T10:00:00Z")
When record_and_detect([x1, x2], {"s": "h"}, ledger_dir=d, model_name="m", now="2026-12-10T11:00:00Z") is called
Then its current maps "attribute|decision|case|thickness" to ["3 cm", {"actor": "person:ann", "at": "2026-12-10T10:00:00Z",
  "note": "invoice"}] (the later resolution, made on the superseded item, wins)
```
