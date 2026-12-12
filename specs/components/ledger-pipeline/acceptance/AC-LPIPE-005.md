# AC-LPIPE-005

Covers: R-LPIPE-001
Kind: generated-test

```gherkin
Given an empty temporary directory d, fact dicts (fp-records to_dict form; location start 0 end 5, confidence 0.9; other fields None)
    fa entity action_item "Reallocate to Llodra", evidence source_id "a", quote "to me";
    fb entity decision "Allocate to Ader", evidence source_id "b", quote "Ader",
  extractions {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]} and
    {"source_id": "b", "pass_no": 1, "prompt_version": "p", "facts": [[fb, None]]},
  and a stub call that records its arguments and returns {"pairs": [{"a": 1, "b": 2, "confidence": 0.9}]} when the schema's
    properties have "pairs", else {"groups": []}
When record_and_detect(extractions, {"a": "ha", "b": "hb"}, ledger_dir=d/"led", model_name="m", now="2026-12-12T10:00:00Z",
  match_model="m", call=stub, cache_dir=d/"llm") is called
Then the stub was called exactly once, with a schema whose properties have "pairs", model "m" and cache_dir d/"llm"
And the result has open 1 and open_by_kind {"contradiction": 1}
And the discrepancy batch's one row has kind "contradiction" and claim_key "entity|action_item|reallocate to llodra"
```
