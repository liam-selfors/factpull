# AC-DISC2-006

Covers: R-DISC2-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with no events whose runs (all model "m", prompt_version "p") are
    r1: source "s", content_hash "h", pass_no 1, started_at "2026-12-09T10:00:00Z";
    r2: source "s", content_hash "h", pass_no 2, started_at "2026-12-09T10:00:01Z";
    ru: source "u", content_hash "hu", pass_no 1, started_at "2026-12-09T10:00:00Z",
  and whose observations, in this order (facts in fp-records to_dict form with evidence source_id its run's source,
    claim_key from fact-ledger claim_key, confidence 0.9 and quote "q" unless stated), are
    p1 (r1) and p2 (r2): relationship action_item "Report" relation "owned_by" target person "Ada";
    p3 (r1) with quote "Ada said ship" and p4 (r2) with quote "ship it": entity decision "Ship";
    p5 (r1) and p6 (r2): attribute decision "Case" attribute "thickness" value "3 cm";
    q1 (ru): entity risk "Weak", confidence 0.6, quote "w"; q2 (ru): entity risk "Strong", confidence 0.9
And current {"s": "h", "u": "hu"}
When detect(ledger, current, now="2026-12-09T11:00:00Z") is called
Then discrepancies == [Discrepancy(discrepancy_id=discrepancy_id("low_support", "entity|risk|weak"), kind="low_support",
  claim_key="entity|risk|weak", status="open", values=["true"], observation_ids=[q1's observation_id], source_ids=["u"],
  suggested_check="One weak sighting (confidence 0.6). Confirm \"w\" in u.", opened_at="2026-12-09T11:00:00Z")]
And the ClaimValue of "attribute|decision|case|thickness" == ClaimValue(claim_key="attribute|decision|case|thickness",
  value="3 cm", observations=2, first_seen="2026-12-09T10:00:00Z", last_seen="2026-12-09T10:00:01Z")
And new_events is exactly one event, action "opened", for that discrepancy
```
