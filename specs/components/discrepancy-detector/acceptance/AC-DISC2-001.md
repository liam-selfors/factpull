# AC-DISC2-001

Covers: R-DISC2-001
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) whose runs are, for source "s" with content_hash "h1", model "m", prompt_version "p":
    r1 (pass 1, started_at "2026-12-09T10:00:00Z") and r2 (pass 2, started_at "2026-12-09T10:00:01Z"),
  and r0 for "s" with content_hash "h0", prompt_version "p", started_at "2026-12-01T10:00:00Z",
  and whose observations (each with claim_key from fact-ledger claim_key, evidence quote "q", source_id "s", confidence 0.9 unless stated) are:
    o0 (r0): attribute decision "Case thickness" attribute "value" value "3 cm";
    o1 (r1): attribute decision "Case thickness" attribute "value" value "2.5 cm";
    o2 (r2): attribute decision "case thickness" attribute "value" value "2.5 cm";
    o3 (r1): entity action_item "Write report" (only in pass 1);
    o4 (r1): attribute decision "Case thickness" attribute "value" value "2 cm";
    o5 (r1) and o6 (r2): relationship decision "Remove LCD" relation "supersedes" target decision "Basic LCD";
    o7 (r1) and o8 (r2): entity risk "Yellow" with confidence 0.6
  and no events, and current {"s": "h1"}
When detect(ledger, current, now="2026-12-09T11:00:00Z") is called
Then its claims are, in order, the claims of o1, o3, o5 and o7
And the "Case thickness" claim has entity_name "Case thickness", subject "value", support 2, runs 2,
  first_seen "2026-12-01T10:00:00Z", last_seen "2026-12-09T10:00:01Z" and current_value "2 cm"
  (pass 1's standing value is o4's "2 cm", later in the ledger than o1 at the same start; pass 2's is "2.5 cm";
  the tie goes to the smaller string)
And its ClaimValues are, in order, ("3 cm", observations 1), ("2.5 cm", 2) and ("2 cm", 1)
And the "Write report" claim has support 1 and runs 2
```
