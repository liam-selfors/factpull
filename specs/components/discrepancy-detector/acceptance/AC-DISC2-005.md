# AC-DISC2-005

Covers: R-DISC2-003
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) whose runs (all prompt_version "p", pass_no 1) are
    ra: source "s", content_hash "h0", model "m", started_at "2026-12-09T09:00:00Z";
    rb: source "s", content_hash "h1", model "m", started_at "2026-12-09T10:00:00Z";
    rc: source "s", content_hash "h1", model "m2", started_at "2026-12-09T11:00:00Z";
    rt: source "t", content_hash "t1", model "m", started_at "2026-12-09T10:00:00Z",
  whose observations, in this order (facts in fp-records to_dict form with evidence quote "q", source_id its run's source,
    claim_key from fact-ledger claim_key), are
    oa (ra), ob (rb), oc (rc): attribute decision "Budget" attribute "amount" value "5k", "9k" and "7k", confidence 0.9;
    ot (rt): entity risk "Delay", confidence 0.9; ox (rc): entity risk "X", confidence 0.5;
    oy (rt): entity risk "Y", confidence 0.5; oz (rt): entity risk "Z", confidence 0.5,
  and whose events, with actor "rule:detector", note and value None, and fingerprint "true" unless stated, are, with i(n) meaning
    discrepancy_id("low_support", "entity|risk|<n>"):
    i(x) opened at "2026-12-01T00:00:00Z"; i(y) opened at "2026-12-02T00:00:00Z"; i(z) opened at "2026-12-03T00:00:00Z";
    i(z) resolved at "2026-12-04T00:00:00Z" with value "true"; i(w) opened at "2026-12-05T00:00:00Z";
    i(v) opened at "2026-12-06T00:00:00Z"; i(v) closed at "2026-12-07T00:00:00Z" with fingerprint None
And current {"s": "h1", "t": "t1"}
When detect(ledger, current, now="2026-12-09T12:00:00Z") is called
Then claims[0] == Claim(claim_key="attribute|decision|budget|amount", kind="attribute", entity_type="decision",
  entity_name="Budget", subject="amount", target_name=None, current_value="7k", support=1, runs=1,
  first_seen="2026-12-09T09:00:00Z", last_seen="2026-12-09T11:00:00Z")
And the claims' entity names are, in order, "Budget", "Delay", "X", "Y" and "Z"
And the discrepancies are exactly, in order, low_support for X (status "open", opened_at "2026-12-01T00:00:00Z"),
  for Y (status "open", opened_at "2026-12-02T00:00:00Z") and for Z (status "resolved", opened_at "2026-12-03T00:00:00Z")
And new_events is exactly one event: discrepancy_id i(w), action "closed", actor "rule:detector", at "2026-12-09T12:00:00Z",
  note "no longer observed", value None, fingerprint None
```
