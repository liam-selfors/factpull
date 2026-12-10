# AC-LPIPE-004

Covers: R-LPIPE-001
Kind: generated-test

```gherkin
Given an empty temporary directory d, fact dicts (fp-records to_dict form; location start 0 end 5, confidence 0.9; other fields None)
    t5 attribute risk "CMP deal misallocated" attribute "amount" value "$5 MM", evidence source_id "a", quote "$5 MM";
    t4 attribute decision "Original value" attribute "value" value "$4 MM", evidence source_id "b", quote "$4 MM",
  extractions {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[t5, None]]} and
    {"source_id": "b", "pass_no": 1, "prompt_version": "p", "facts": [[t4, None]]},
  and a stub call that records its arguments and returns {"groups": [{"members": [1, 2], "confidence": 0.9}]}
When record_and_detect(extractions, {"a": "ha", "b": "hb"}, ledger_dir=d/"led", model_name="m", now="2026-12-10T10:00:00Z",
  match_model="m", call=stub, cache_dir=d/"llm") is called
Then the stub was called once with model "m" and cache_dir d/"llm"
And the result has open 1 and open_by_kind {"value_conflict": 1}
And the discrepancy batch's one row has claim_key "attribute|risk|cmp deal misallocated|amount" and observed_values "$4 mm / $5 mm"
And d/"led"/"observations.jsonl"'s second observation still has claim_key "attribute|decision|original value|value"

When record_and_detect is called the same way without match_model and call, in a fresh directory
Then the result has open 0
```
