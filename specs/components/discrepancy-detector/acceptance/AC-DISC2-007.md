# AC-DISC2-007

Covers: R-DISC2-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) whose runs, all for source "s" with content_hash "h", model "m" and prompt_version "p", are
    r1 (pass 1, started_at "2026-12-09T10:00:00Z") and r2 (pass 2, started_at "2026-12-09T10:00:01Z"),
  whose observations (facts in fp-records to_dict form, evidence source_id "s", quote "q", confidence 0.9; claim_key from
    fact-ledger claim_key unless stated) are
    a1 (r1): entity risk "Delay";
    a2 (r1): attribute risk "Delay" attribute "cost" value "5k";
    a3 (r1) and a4 (r2): relationship action_item "Plan" relation "owned_by" target person "Ada";
    a5 (r1): relationship action_item "Plan" relation "raised_by" target person "Bo";
    a6 (r1): entity person "Bo";
    a7 (r1): entity person "Cy", with "entity_key" "entity|person|cyrus";
    a8 (r1): entity person "Cyrus";  a9 (r2): entity person "Cyrus";
    a10 (r1): relationship action_item "Plan" relation "informs" target person "Cyrus", with "target_key" "entity|person|cy";
    b1 (r1) and b2 (r2): attribute decision "Case" attribute "material" value "plastic" and "rubber"
  and events: opened for discrepancy_id("value_conflict", "attribute|decision|case|material") at "2026-12-09T09:00:00Z"
    with fingerprint "plastic|rubber"; resolved for it at "2026-12-09T09:30:00Z" by "person:reviewer" with value "rubber" and
    fingerprint "plastic|rubber"; reopened for it at "2026-12-09T09:45:00Z" with fingerprint "metal|plastic"
And current {"s": "h"}
When detect(ledger, current, now="2026-12-09T11:00:00Z") is called
Then the unstable discrepancies are exactly, in order, those for "entity|risk|delay", "entity|person|bo" and
  "entity|person|cy" (a7's own claim_key)
And there is no unstable discrepancy for a2's claim (its entity Delay is unstable), for a5's claim (its target Bo is unstable)
  or for a10's claim (its target_key names the unstable "entity|person|cy")
And the "Case" claim's current_value is "plastic" (the reopened resolution no longer counts; plastic and rubber tie and
  plastic is the smaller string), the value_conflict for it has status "open",
  and new_events holds no event for it

Given the same ledger without the reopened event
When detect is called with the same arguments
Then the value_conflict has status "resolved" and the "Case" claim's current_value is "rubber"
```
