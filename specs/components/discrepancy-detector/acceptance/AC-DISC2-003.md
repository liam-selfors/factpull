# AC-DISC2-003

Covers: R-DISC2-003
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
  and no events, and current {"s": "h1"}, with the observations recorded in the ledger in the order listed
When detect(ledger, current, now="2026-12-09T11:00:00Z") is called
Then new_events are, in order, "opened" for the value_conflict, "opened" for the unstable one and "accepted" for the superseded one,
  each with actor "rule:detector", at "2026-12-09T11:00:00Z", and event_id the first 16 hex characters of
  sha256(<discrepancy_id> + "|" + <action> + "|2026-12-09T11:00:00Z"); the value_conflict's fingerprint is "2 cm|2.5 cm"

Given those events added to the ledger, a "resolved" event for the value_conflict (actor "person:reviewer", value "2.5 cm",
  fingerprint "2 cm|2.5 cm", at "2026-12-09T12:00:00Z"), and o3 removed
When detect is called with now "2026-12-09T13:00:00Z"
Then the value_conflict has status "resolved", the "Case thickness" claim's current_value is "2.5 cm",
  and new_events is exactly one "closed" event for the unstable discrepancy with note "no longer observed" and fingerprint None

Given also o9 (r2): attribute decision "Case thickness" attribute "value" value "4 cm"
When detect is called with now "2026-12-09T14:00:00Z"
Then the value_conflict has status "open", values ["2 cm", "2.5 cm", "4 cm"], opened_at "2026-12-09T14:00:00Z",
  and new_events holds a "reopened" event for it
```
