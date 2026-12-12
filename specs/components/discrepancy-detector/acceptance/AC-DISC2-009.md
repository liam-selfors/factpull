# AC-DISC2-009

Covers: R-DISC2-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with no events whose runs are ra (source "a", content_hash "ha") and rb (source "b", content_hash "hb"),
    both model "m", prompt_version "p", pass 1, and whose observations, in this order (facts in fp-records to_dict form,
    evidence source_id their run's source, quote "q", confidence 0.9, claim_key from fact-ledger claim_key unless stated), are
    x1 (ra): entity action_item "Reallocate CMP value to Llodra";
    x2 (rb): attribute decision "Deal allocation" attribute "owner" value "Jeff Ader";
    x3 (rb): relationship decision "Deal allocation" relation "decided_by" target person "John Llodra";
    x5 (ra): attribute risk "CMP" attribute "amount" value "$5 MM";
    x4 (rb): attribute decision "Original value" attribute "value" value "$4 MM", with claim_key "attribute|risk|cmp|amount"
      and entity_key "entity|decision|original value" (as claim matching sets them);
    x6 (rb): entity decision "Original value"
And A = "entity|action_item|reallocate cmp value to llodra", B = "attribute|decision|deal allocation|owner",
  C = "relationship|decision|deal allocation|decided_by|person|john llodra", D = "attribute|risk|cmp|amount" and
  E = "entity|decision|original value"
When detect(ledger, {"a": "ha", "b": "hb"}, now="2026-12-10T10:00:00Z",
  contradictions=[[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]]) is called
Then the discrepancies' (kind, claim_key) are exactly ("value_conflict", D) and ("contradiction", A), in that order
  ([C, A] and [B, A] concern the same two entities and B is an attribute, so [B, A] is kept; [E, D] is dropped because D
  already holds E's observation x4)
And the contradiction has discrepancy_id discrepancy_id("contradiction", A + "||" + B), status "open", values
  ['action_item "Reallocate CMP value to Llodra"', 'decision "Deal allocation": owner = jeff ader'], observation_ids
  [x1's id, x2's id], source_ids ["a", "b"] and suggested_check
  'These claims disagree: action_item "Reallocate CMP value to Llodra" / decision "Deal allocation": owner = jeff ader. Check which one holds now.'

When detect is called with contradictions [[C, A]] only
Then the contradiction's values are ['action_item "Reallocate CMP value to Llodra"', 'decision "Deal allocation" decided_by "John Llodra"']

When detect is called with no contradictions
Then the only discrepancy is the value_conflict
```
