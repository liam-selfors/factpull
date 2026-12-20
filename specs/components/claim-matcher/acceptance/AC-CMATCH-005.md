# AC-CMATCH-005

Covers: R-CMATCH-005
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with no events whose runs are ra (source "a", content_hash "ha"), rb (source "b", content_hash "hb")
    and rx (source "a", content_hash "hx"), and whose observations, in this order (facts in fp-records to_dict form, attribute
    facts of decision "Case", evidence source_id their run's source, location 0-5, confidence 0.9, claim_key from
    fact-ledger claim_key), are
    y1 (ra): attribute "material" value "mostly plastic", quote "mostly plastic";
    y2 (rb): attribute "material" value "Plastic", quote "plastic case";
    y3 (ra): attribute "material" value "mostly plastic", quote "q2";
    y4 (ra): attribute "colours" value 1, quote "one colour";  y5 (rb): attribute "colours" value "yellow", quote "yellow";
    y6 (ra): attribute "width" value "3 cm", quote "w";  y7 (rb): attribute "width" value "3  CM", quote "w2";
    y8 (rx): attribute "height" value "9 cm", quote "h";  y9 (ra): attribute "height" value "10 cm", quote "h2";
    y10 (ra): attribute "rubber" value True, quote "r1";  y11 (rb): attribute "rubber" value False, quote "r2"
  and a stub call that records its arguments and returns {"judgments": [
    {"n": 1, "verdict": "same", "value": "plastic", "confidence": 0.9},
    {"n": 1, "verdict": "conflict", "value": "", "confidence": 0.9},
    {"n": 2, "verdict": "different", "value": "", "confidence": 0.8},
    {"n": 3, "verdict": "conflict", "value": "", "confidence": 0.6},
    {"n": 3, "verdict": "maybe", "value": "", "confidence": 0.9},
    {"n": 5, "verdict": "same", "value": "x", "confidence": 0.9}]}
When judge_values(ledger, {"a": "ha", "b": "hb"}, model="m1", call=stub, cache_dir="c") is called
Then the stub was called once, as stub(JUDGE_PROMPT, prompt, JUDGE_SCHEMA, model="m1", cache_dir="c"), with prompt exactly
  '1. decision "Case": material | "mostly plastic" ("mostly plastic", a); "Plastic" ("plastic case", b);\n'
  '2. decision "Case": colours | "1" ("one colour", a); "yellow" ("yellow", b);\n'
  '3. decision "Case": rubber | "true" ("r1", a); "false" ("r2", b);'
And it returns exactly {"attribute|decision|case|material": {"verdict": "same", "value": "plastic"},
  "attribute|decision|case|colours": {"verdict": "different", "value": None}}
  (width's values normalize alike, height's 9 cm is from a stale run, and line 3 has only a weak and an unknown verdict)

When judge_values is called the same way with a stub that returns {"facts": []}
Then it returns {}

When judge_values(ledger, {"a": "ha", "b": "hb"}, model=None, call=stub) is called with a fresh stub
Then it returns {} and the stub is not called

And VERDICTS is ("same", "different", "conflict")
```
