# AC-CMATCH-002

Covers: R-CMATCH-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with no events whose runs are rm (source "m", content_hash "hm"), re (source "e", content_hash "he")
    and rx (source "m", content_hash "hx"), and whose observations, in this order (facts in fp-records to_dict form, evidence
    source_id their run's source, location 0-5, confidence 0.9, claim_key from fact-ledger claim_key), are
    g1 (rm): attribute risk "CMP deal misallocated" attribute "amount" value "$5 MM", quote "The $5 MM of orig value";
    g2 (re): attribute decision "Original value" attribute "value" value "$4 MM", quote "is $4 MM, not $5 MM";
    g3 (re): attribute decision "Allocation" attribute "owner" value "Jeff Ader", quote "allocated to Jeff Ader";
    g4 (rx): attribute risk "Old" attribute "x" value "1", quote "q";  g5 (re): entity decision "Original value", quote "q";
    g6 (rm): the same fact as g1
  and a stub call that records its arguments and returns {"groups": [{"members": [2, 1, 1], "confidence": 0.9},
    {"members": [3, 1], "confidence": 0.95}, {"members": [3, 9], "confidence": 0.9}, {"members": [1, 3], "confidence": 0.5}]}
When canonicalize(ledger, {"m": "hm", "e": "he"}, model="m1", call=stub, cache_dir="c") is called
Then the stub was called once, as stub(ALIGN_PROMPT, prompt, ALIGN_SCHEMA, model="m1", cache_dir="c"), with prompt exactly
  "1. risk \"CMP deal misallocated\": amount = $5 MM | \"The $5 MM of orig value\" | m\n2. decision \"Original value\": value = $4 MM | \"is $4 MM, not $5 MM\" | e\n3. decision \"Allocation\": owner = Jeff Ader | \"allocated to Jeff Ader\" | e"
And g2's result has claim_key "attribute|risk|cmp deal misallocated|amount" and raw_claim_key "attribute|decision|original value|value"
And the results of g1, g3, g4, g5 and g6 have claim_key equal to raw_claim_key

When canonicalize(ledger, {"m": "hm", "e": "he"}, model=None, call=stub) is called with a fresh stub
Then the stub is not called and g2's result has claim_key "attribute|decision|original value|value"

Given a ledger holding only g1 and g4
When canonicalize(ledger, {"m": "hm", "e": "he"}, model="m1", call=stub) is called with a fresh stub
Then the stub is not called

Given a ledger with one run (source "s", content_hash "h") and 301 attribute observations of entity "x" (type "t") with
  attributes "a1" to "a301", value "v", quote "q", and a stub that returns {"groups": []}
When canonicalize(ledger, {"s": "h"}, model="m1", call=stub) is called
Then the stub was called twice, its first prompt has 300 lines, and its second prompt is "1. t \"x\": a301 = v | \"q\" | s"
```
