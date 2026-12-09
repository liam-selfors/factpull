# AC-DISC2-002

Covers: R-DISC2-002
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
Then its discrepancies' (kind, status) are, in order, ("value_conflict", "open") for "Case thickness",
  ("unstable", "open") for "Write report", and ("superseded", "accepted") for "Remove LCD"
And the value_conflict has values ["2 cm", "2.5 cm"], observation_ids [o1, o2, o4] ids, source_ids ["s"],
  discrepancy_id discrepancy_id("value_conflict", <its claim_key>), and suggested_check
  "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
And the unstable one has suggested_check 'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
And no discrepancy is about "Yellow" (two observations, so not low_support)

Given the same ledger without o8
When detect is called
Then a low_support discrepancy for "Yellow" is not made either, because it is unstable (1 of 2 passes)
```
