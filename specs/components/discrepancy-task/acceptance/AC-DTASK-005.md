# AC-DTASK-005

Covers: R-DTASK-004
Kind: generated-test

```gherkin
Given the workspace w of AC-DTASK-004, with one more discrepancy row
    ("d4", "unstable", "k1", "open", "plastic", "a.vtt", "Seen in 1 of 2 passes.", 2026-12-20 08:00:00+00)
  and a .factpull/ledger directory holding empty runs.jsonl, observations.jsonl and audit.jsonl files
When main(["resolve", "d2", "--value", "x", "--workspace", w], now="2026-12-20T12:00:00Z") is called
Then it returns 3, stdout is empty, stderr is exactly
  "factpull: --value has no effect on this unstable discrepancy; use --accept to confirm it or --reopen to reopen it\n"
And audit.jsonl is still empty

When main(["resolve", "d4", "--value", "x", "--workspace", w], now="2026-12-20T12:00:00Z") is called
Then it returns 3 and stderr is exactly
  "factpull: --value has no effect on this unstable discrepancy; use --accept to confirm it or --reopen to reopen it, or set the value on d1 (value_conflict)\n"

When main(["resolve", "d3", "--value", "rubber", "--workspace", w], now="2026-12-20T12:00:00Z") is called
Then it returns 0, stdout is "Recorded resolved for d3. The next build applies it.\n", and audit.jsonl holds one
  event with discrepancy_id "d3", action "resolved" and value "rubber"

When main(["resolve", "d2", "--accept", "--workspace", w], now="2026-12-20T13:00:00Z") is called
Then it returns 0 and audit.jsonl's last event has discrepancy_id "d2" and action "accepted"
```
