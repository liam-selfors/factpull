# AC-CMATCH-006

Covers: R-CMATCH-006
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with no events and runs ra (source "a", hash "ha"), rb (source "b", hash "hb"),
    rm1 (source "m", hash "hm", pass 1) and rm2 (source "m", hash "hm", pass 2), and these observations in order
    (fp-records to_dict facts; evidence source_id the run's source, location 0-5, confidence 0.9; claim_key from
    fact-ledger claim_key):
    f1 (rm1): attribute action_item "Forward room details" attribute "due_date" value "2001-12-26",
        quote "Kim will forward details of the room today.";
    f2 (rm2): attribute action_item "Forward room details" attribute "owner" value "Kimberly Hillis", the same quote;
    p1 (rm1): entity person "Kimberly Hillis", quote "Kimberly Hillis";
    d1 (ra): attribute project "Alder" attribute "deadline" value "2024-04-01", quote "Alder is due 1 April";
    d2 (rb): attribute project "Alder" attribute "due_date" value "2024-04-03", quote "due date moved to 3 April";
    c1 (ra): attribute project "Alder" attribute "budget" value "1000", quote "budget of 1000";
    c2 (rb): attribute project "Alder" attribute "cost" value "1200", quote "it will cost 1200";
    v1 (rm1): attribute decision "power source" attribute "choice" value "battery", quote "battery only";
    v2 (rm2): attribute decision "power source" attribute "value" value "battery only", quote "battery only"
  and current {"a": "ha", "b": "hb", "m": "hm"}
And a stub call that returns, for the lines it is given (numbered as Step 2 states), one group per pair
  (f1, f2), (d1, d2), (c1, c2) and (v1, v2), each with confidence 0.9
When canonicalize(ledger, current, model="m1", call=stub, vetoes=V) is called with an empty list V
Then f2's result keeps claim_key "attribute|action_item|forward room details|owner" (a date and a person's name)
And V is [{"rule": "kind", "claim_key": "attribute|action_item|forward room details|due_date",
  "other_claim_key": "attribute|action_item|forward room details|owner", "confidence": 0.9}]
And d2's result has d1's claim key, c2's has c1's, and v2's has v1's (the same values share a word)

Given instead f2 with value "Kim" and f1 with value "today", and also, in run rm1,
    f3: attribute action_item "Send minutes" attribute "due_date" value "friday" and
    f4: attribute action_item "Send minutes" attribute "owner" value "Mei", with other quotes
When canonicalize is called the same way
Then f2 keeps its own claim key and V's first dict has rule "cooccur" (one reading of "Send minutes" gave both slots)

Given a stub that returns the one group of the lines of f1, f2 and d1, with confidence 0.9
When canonicalize is called with V empty
Then f2 keeps its own claim key, d1's result has f1's claim key (it is judged against f1 alone), and V holds one dict
```
