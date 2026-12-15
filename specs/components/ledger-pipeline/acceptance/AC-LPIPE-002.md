# AC-LPIPE-002

Covers: R-LPIPE-002
Kind: generated-test

```gherkin
Given fact dicts (fp-records to_dict form; evidence source_id "s", location start 0 end 1, quote "q", confidence 0.9; other fields None):
    sup relationship decision "Remove LCD" relation "supersedes" target_type decision target_name "Basic LCD";
    t2 attribute decision "Case" attribute "thickness" value "2 cm"; t3 the same with value "3 cm"
  and extractions x1 {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[sup, None], [t2, None]]}
    and x2 {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[sup, None], [t3, None]]}
  and a ledger directory d whose audit.jsonl already holds one event {"event_id": "e0", "at": "2026-12-09T10:00:00Z",
    "discrepancy_id": discrepancy-detector discrepancy_id("value_conflict", "attribute|decision|case|thickness"),
    "action": "resolved", "actor": "person:reviewer", "note": "checked", "value": "3 cm", "fingerprint": "2 cm|3 cm"}
When record_and_detect([x1, x2], {"s": "h"}, ledger_dir=d, model_name="m", now="2026-12-09T11:00:00Z") is called
Then it returns runs_added 2, observations_added 4, open 0, accepted 1, resolved 1 and open_by_kind {}
And the claim batch's row for "attribute|decision|case|thickness" has current_value "3 cm"
And audit.jsonl holds two events, the second with action "accepted"
```
