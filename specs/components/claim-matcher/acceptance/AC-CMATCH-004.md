# AC-CMATCH-004

Covers: R-CMATCH-004
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with no events whose runs are ra (source "a", content_hash "ha"), rb (source "b", content_hash "hb")
    and rx (source "a", content_hash "hx"), and whose observations, in this order (facts in fp-records to_dict form, evidence
    source_id their run's source, location 0-5, confidence 0.9, claim_key from fact-ledger claim_key), are
    x1 (ra): entity action_item "Reallocate to Llodra", quote "reallocate to me";
    x2 (rb): attribute decision "Deal allocation" attribute "owner" value "Jeff Ader", quote "to Jeff Ader after all";
    x3 (rb): entity person "Jeff Ader", quote "Jeff";  x4 (rx): entity risk "Old", quote "q";
    x5 (ra): entity risk "Late", quote "late";  x6 (rb): entity decision "Ship", quote "ship"
  and a stub call that records its arguments and returns {"pairs": [{"a": 2, "b": 1, "confidence": 0.9},
    {"a": 1, "b": 2, "confidence": 0.9}, {"a": 1, "b": 3, "confidence": 0.9}, {"a": 4, "b": 4, "confidence": 0.9},
    {"a": 4, "b": 9, "confidence": 0.9}, {"a": 4, "b": 3, "confidence": 0.5}, {"a": 4, "b": 2, "confidence": 0.8},
    {"a": 3, "b": 4, "confidence": 0.7}]}
When find_contradictions(ledger, {"a": "ha", "b": "hb"}, model="m1", call=stub, cache_dir="c") is called
Then the stub was called once, as stub(CONTRA_PROMPT, prompt, CONTRA_SCHEMA, model="m1", cache_dir="c"), with prompt exactly
  "1. action_item \"Reallocate to Llodra\" | \"reallocate to me\" | a\n2. decision \"Deal allocation\": owner = Jeff Ader | \"to Jeff Ader after all\" | b\n3. risk \"Late\" | \"late\" | a\n4. decision \"Ship\" | \"ship\" | b"
And it returns exactly [["attribute|decision|deal allocation|owner", "entity|action_item|reallocate to llodra"],
  ["entity|risk|late", "entity|decision|ship"]] (pairs within one source, of a line with itself, out of range, below 0.7
  confidence, or repeating an earlier pair are dropped; person x3 and stale x4 are not candidates)

When find_contradictions(ledger, {"a": "ha", "b": "hb"}, model=None, call=stub) is called with a fresh stub
Then it returns [] and the stub is not called
```
