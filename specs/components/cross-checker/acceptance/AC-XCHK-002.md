# AC-XCHK-002

Covers: R-XCHK-002
Kind: generated-test

```gherkin
Given table T1 {"source_id": "sources/spec.csv", "entity": "spec", "columns": ["item", "choice", "note"],
    "rows": [["case material", "rubber", None], ["power source", "battery", None]]},
  claims (types.SimpleNamespace) c1 {claim_key "k1", kind "attribute", entity_type "decision", entity_name "Case material",
    subject "value", current_value "plastic"} and c2 {claim_key "k2", kind "entity", entity_type "decision",
    entity_name "power source", subject None, current_value "true"},
  and a stub call returning {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9},
    {"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.95}, {"n": 2, "verdict": "agrees", "column": "choice",
    "confidence": 0.9}, {"n": 2, "verdict": "disagrees", "column": "note", "confidence": 0.9},
    {"n": 2, "verdict": "disagrees", "column": "colour", "confidence": 0.9}, {"n": 2, "verdict": "disagrees", "column": "choice",
    "confidence": 0.6}, {"n": 3, "verdict": "disagrees", "column": "choice", "confidence": 0.9},
    {"n": 2, "verdict": "disagrees", "column": "choice", "confidence": 0.7}]}
When find_cross_source([c1, c2], [T1], [], model="m", call=stub) is called
Then it returns exactly [{"claim_key": "k1", "source_id": "sources/spec.csv", "entity": "spec", "row": 1, "column": "choice",
  "value": "rubber", "confidence": 0.9}, {"claim_key": "k2", "source_id": "sources/spec.csv", "entity": "spec", "row": 2,
  "column": "choice", "value": "battery", "confidence": 0.7}]
  (agrees, an empty cell, an unknown column, low confidence, an out-of-range number and a repeat give nothing)

When find_cross_source([c1, c2], [T1], [], model="m", call=stub, quotes={"k1": "We used plastic."}) is called with a fresh stub
Then the stub's prompt is exactly
  "1. Claim: decision \"Case material\": value = plastic (said: \"We used plastic.\") | Row 1 of spec (sources/spec.csv): item=case material; choice=rubber\n2. Claim: decision \"power source\" | Row 2 of spec (sources/spec.csv): item=power source; choice=battery"

When find_cross_source([], [T1], [], model="m", call=stub) is called with a fresh stub
Then it returns [] and the stub is not called
```
