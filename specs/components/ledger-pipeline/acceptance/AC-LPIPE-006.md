# AC-LPIPE-006

Covers: R-LPIPE-001
Kind: generated-test

```gherkin
Given an empty temporary directory d, a fact dict fc (fp-records to_dict form; other fields None): attribute decision "Case material"
    attribute "value" value "plastic", evidence source_id "a", location start 0 end 7, quote "plastic", confidence 0.9,
  the extraction {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[fc, None]]},
  participants [{"participant_id": "ann@x.com", "display_name": "Ann Lee", "email": "ann@x.com", "handle": None}],
  entities [{"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}],
  tables [{"source_id": "sources/people.csv", "entity": "people", "columns": ["name"], "rows": [["Ader, Jeff"]]},
    {"source_id": "sources/spec.csv", "entity": "spec", "columns": ["item", "choice"], "rows": [["case material", "rubber"]]}],
  and a stub call that records its arguments and returns, by the schema's properties, {"groups": []} for "groups",
    {"pairs": []} for "pairs" and {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9}]} for "checks"
When record_and_detect([extraction], {"a": "ha"}, ledger_dir=d/"led", model_name="m", now="2026-12-12T10:00:00Z",
  match_model="m", call=stub, cache_dir=d/"llm", participants=participants, entities=entities, tables=tables) is called
Then the result has parties 2, open 1 and open_by_kind {"cross_source": 1}
And the stub was called with a "checks" schema exactly once, and that call's prompt contains '(said: "plastic")'
And the model's last two entity type names are "party" and "party_member"
And the discrepancy batch's one row has kind "cross_source" and claim_key "attribute|decision|case material|value"

When record_and_detect is called the same way in a fresh directory without tables
Then the result has parties 2 (Ann Lee and Jeff Ader), open 0, and the stub was not called with a "checks" schema
```
