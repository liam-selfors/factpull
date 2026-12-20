# AC-DISC2-013

Covers: R-DISC2-005
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with one pass-1 run per source, model "m", prompt_version "p", started_at
    "2026-12-20T10:00:00Z": r1 for "a" (hash "ha") and r2 for "b" (hash "hb"),
  and observations (claim_key from fact-ledger claim_key, evidence quote "q", confidence 0.9):
    o1 (r1): attribute decision "Case" attribute "material" value "mostly plastic";
    o2 (r2): attribute decision "Case" attribute "material" value "plastic";
    o3 (r1): attribute decision "Case" attribute "colours" value "1";
    o4 (r2): attribute decision "Case" attribute "colours" value "yellow";
    o5 (r1): attribute decision "Case" attribute "height" value "10 cm";
    o6 (r2): attribute decision "Case" attribute "height" value "2.5 cm"
  and no events, and current {"a": "ha", "b": "hb"}
When detect(ledger, current, now="2026-12-20T11:00:00Z", judgments={
    "attribute|decision|case|material": {"verdict": "same", "value": "Plastic"},
    "attribute|decision|case|colours": {"verdict": "different", "value": None},
    "attribute|decision|case|height": {"verdict": "conflict", "value": None}}) is called
Then the only value_conflict is for "attribute|decision|case|height", with values ["10 cm", "2.5 cm"]
And the "material" claim's current_value is "plastic" and its ClaimValues are still "mostly plastic" and "plastic"
And the "colours" claim's current_value is "1" (no judged value: the standing values tie and "1" is the smaller)

When detect is called on the same ledger with judgments None
Then there are exactly three value_conflicts, for material, colours and height
And the "material" claim's current_value is "mostly plastic"
```
