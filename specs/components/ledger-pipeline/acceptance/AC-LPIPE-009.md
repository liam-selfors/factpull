# AC-LPIPE-009

Covers: R-LPIPE-004
Kind: generated-test

```gherkin
Given fact dicts (fp-records to_dict form; evidence location start 0 end 1, quote "q", confidence 0.9; other fields None):
    c2 attribute project "Alpha" attribute "cost" value "2000" (evidence source_id "march.eml");
    c1 the same with value "1000" (evidence source_id "january.eml")
  and extractions {"source_id": "march.eml", "pass_no": 1, "prompt_version": "p", "facts": [[c2, "m1"]]}
    and {"source_id": "january.eml", "pass_no": 1, "prompt_version": "p", "facts": [[c1, "j1"]]}, in that order
  and an empty ledger directory d
When record_and_detect(those extractions, {"march.eml": "h1", "january.eml": "h2"}, ledger_dir=d, model_name="m",
    now="2026-12-20T11:00:00Z", said={"march.eml": {"m1": ["2024-03-04T10:00:00Z", "time"]},
    "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time"]}}) is called
Then the claim batch's row for "attribute|project|alpha|cost" has current_value "2000"
And it returns open 0 and accepted 1

When the same call is made on a new empty ledger directory without said
Then that row's current_value is "1000" and it returns open 1 with open_by_kind {"value_conflict": 1}
```
