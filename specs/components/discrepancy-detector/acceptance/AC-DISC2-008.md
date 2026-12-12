# AC-DISC2-008

Covers: R-DISC2-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with no events whose runs, all for source "s" with model "m" and prompt_version "p", are
    p0 (content_hash "h00", pass 1, started_at "2026-12-09T08:00:00Z");
    p1 and p2 (content_hash "h0", passes 1 and 2, started_at "2026-12-09T09:00:00Z" and "2026-12-09T09:00:01Z");
    c1 and c2 (content_hash "h1", passes 1 and 2, started_at "2026-12-09T10:00:00Z" and "2026-12-09T10:00:01Z"),
  and whose observations, in this order (facts in fp-records to_dict form, evidence source_id "s", quote "q", confidence 0.9
    unless stated, claim_key from fact-ledger claim_key), are
    k0 (p0): entity risk "Ancient";
    k1 (p1) and k2 (p2): entity risk "Over budget", quote "point three";
    k3 (p1) and k4 (p2): attribute risk "Over budget" attribute "amount" value "0.3";
    k5 (p1): entity decision "Half seen";
    k6 (p1), k7 (p2), k8 (c1) and k9 (c2): entity decision "Kept";
    k10 (c1): attribute decision "Case" attribute "material" value "rubber";
    k11 (c2): attribute decision "Case" attribute "material" value "plastic"
And current {"s": "h1"}
When detect(ledger, current, now="2026-12-09T11:00:00Z") is called
Then the claims' claim_keys are, in order, "entity|decision|kept", "attribute|decision|case|material", "entity|risk|over budget"
  and "attribute|risk|over budget|amount"
And the third claim == Claim(claim_key="entity|risk|over budget", kind="entity", entity_type="risk", entity_name="Over budget",
  subject=None, target_name=None, current_value="true", support=0, runs=2, first_seen="2026-12-09T09:00:00Z",
  last_seen="2026-12-09T09:00:01Z"), and the fourth claim has current_value "0.3" and support 0
And the "Case" claim's current_value is "plastic" (rubber and plastic tie; plastic is the smaller string)
And the discrepancies' (kind, claim_key) are exactly ("value_conflict", "attribute|decision|case|material") and
  ("dropped", "entity|risk|over budget"), in that order
And the dropped one has values ["true"], observation_ids [k1's id, k2's id], source_ids ["s"], status "open" and suggested_check
  'Seen in every pass of the previous version of s but in none of the current one. Check whether "point three" was removed or missed.'
```
