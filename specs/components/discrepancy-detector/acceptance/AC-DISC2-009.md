# AC-DISC2-009

Covers: R-DISC2-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with no events whose runs are ra (source "a", content_hash "ha") and rb (source "b", content_hash "hb"),
    both model "m", prompt_version "p", pass 1, and whose observations, in this order (facts in fp-records to_dict form,
    evidence source_id their run's source, quote "q", confidence 0.9, claim_key from fact-ledger claim_key), are
    x1 (ra): entity action_item "Reallocate CMP value to Llodra";
    x2 (rb): attribute decision "Deal allocation" attribute "owner" value "Jeff Ader";
    x3 (rb): relationship decision "Deal allocation" relation "decided_by" target person "John Llodra"
And A = "entity|action_item|reallocate cmp value to llodra", B = "attribute|decision|deal allocation|owner" and
  C = "relationship|decision|deal allocation|decided_by|person|john llodra"
When detect(ledger, {"a": "ha", "b": "hb"}, now="2026-12-10T10:00:00Z",
  contradictions=[[B, A], [A, B], ["entity|x|missing", A], [A, A], [C, A]]) is called
Then the discrepancies are exactly two, both of kind "contradiction" and status "open", with claim_key A
And the first has discrepancy_id discrepancy_id("contradiction", A + "||" + B), values
  ['action_item "Reallocate CMP value to Llodra"', 'decision "Deal allocation": owner = jeff ader'], observation_ids
  [x1's id, x2's id], source_ids ["a", "b"] and suggested_check
  'These claims disagree: action_item "Reallocate CMP value to Llodra" / decision "Deal allocation": owner = jeff ader. Check which one holds now.'
And the second has discrepancy_id discrepancy_id("contradiction", A + "||" + C) and values
  ['action_item "Reallocate CMP value to Llodra"', 'decision "Deal allocation" decided_by "John Llodra"']
And new_events holds two "opened" events, one for each

When detect is called with the same ledger and current and no contradictions
Then there are no discrepancies
```
