# AC-LPIPE-011

Covers: R-LPIPE-006
Kind: generated-test

```gherkin
Given fact dicts (fp-records to_dict form; evidence location start 0 end 1, quote "q", confidence 0.9; other fields None):
    a1 attribute project "Alpha" attribute "cost" value "1000" (evidence source_id "a.eml");
    b1 the same with value "1000" (evidence source_id "b.eml")
  and extractions {"source_id": "a.eml", "pass_no": 1, "prompt_version": "p", "facts": [[a1, "m1"]]}
    and {"source_id": "b.eml", "pass_no": 1, "prompt_version": "p", "facts": [[b1, "m2"]]}, in that order
  and an empty ledger directory d
When record_and_detect(those extractions, {"a.eml": "h1", "b.eml": "h2"}, ledger_dir=d, model_name="m",
    now="2026-12-20T11:00:00Z") is called
Then d's claims.jsonl registers two claim IDs for "attribute|project|alpha|cost" (one per source), the first for a.eml
And the claim batch's row for "attribute|project|alpha|cost" has claim_id and group_id both that first ID
And d's groups.jsonl holds exactly one line: the second ID named by the first, with at "2026-12-20T11:00:00Z"
And the claim_veto batch has no rows

When the same call is made again with now "2026-12-20T12:00:00Z"
Then groups.jsonl is unchanged and the claim row's group_id is the same

Given instead one source "m.eml" with two passes: pass 1 [[v1, "m1"]] and pass 2 [[v2, "m1"]], where v1 is attribute
    decision "Power source" attribute "choice" value "battery" and v2 the same with attribute "value"
  (claim identity joins them into one claim ID; their claim keys differ), and a new empty ledger directory e
When record_and_detect is called on them with ledger_dir=e
Then the claim rows for "attribute|decision|power source|choice" and "attribute|decision|power source|value" have
  the same group_id
```
