# AC-DISC2-010

Covers: R-DISC2-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with no events, one run r1 (source "m", content_hash "h", model "m", prompt_version "p", pass 1),
  and observations (facts in fp-records to_dict form, evidence source_id "m", quote "q", confidence 0.9, claim_key from
  fact-ledger claim_key) y1: attribute decision "Case" attribute "material" value "Plastic", y2: entity risk "Delay" and
  y3: entity decision "Case"
And K = "attribute|decision|case|material"
When detect(ledger, {"m": "h"}, now="2026-12-12T10:00:00Z", cross_source=[
  {"claim_key": K, "source_id": "sources/spec.csv", "entity": "spec", "row": 1, "column": "choice", "value": "rubber", "confidence": 0.9},
  {"claim_key": K, "source_id": "sources/spec.csv", "entity": "spec", "row": 1, "column": "item", "value": "x", "confidence": 0.8},
  {"claim_key": "entity|decision|case", "source_id": "sources/spec.csv", "entity": "spec", "row": 1, "column": "choice",
   "value": "rubber", "confidence": 0.9},
  {"claim_key": "entity|decision|case", "source_id": "sources/spec.csv", "entity": "spec", "row": 2, "column": "choice",
   "value": "metal", "confidence": 0.9},
  {"claim_key": "entity|x|missing", "source_id": "s", "entity": "t", "row": 1, "column": "c", "value": "v", "confidence": 0.9},
  {"claim_key": "entity|risk|delay", "source_id": "sources/plan.csv", "entity": "plan", "row": 3, "column": "status", "value": "none",
   "confidence": 0.9}]) is called
Then the discrepancies are exactly three of kind "cross_source", status "open": the first with claim_key K, discrepancy_id
  discrepancy_id("cross_source", K + "||sources/spec.csv#spec:1"), values ['decision "Case": material = plastic',
  "spec row 1: choice = rubber"], observation_ids [y1's id], source_ids ["m", "sources/spec.csv"] and suggested_check
  'The conversations say decision "Case": material = plastic; sources/spec.csv row 1 has choice = "rubber". Check which is right and correct the other.'
And the second has claim_key "entity|decision|case" and values ['decision "Case"', "spec row 2: choice = metal"]
  (its row 1 finding is skipped because the attribute claim K covers row 1)
And the third has claim_key "entity|risk|delay" and values ['plan row 3: status = none', 'risk "Delay"']
And new_events holds three "opened" events
```
