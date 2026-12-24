# AC-DISC2-014

Covers: R-DISC2-006
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with one pass-1 run per source, model "m", prompt_version "p", started_at
    "2026-12-20T10:00:00Z": r1 for "march.eml" (hash "h1") and r2 for "january.eml" (hash "h2"),
  and observations (claim_key from fact-ledger claim_key, evidence quote "q", confidence 0.9):
    o1 (r1, message_id "m1"): attribute project "Project Alpha" attribute "cost" value "2000";
    o2 (r2, message_id "j1"): attribute project "Project Alpha" attribute "cost" value "1000"
  and no events, and current {"march.eml": "h1", "january.eml": "h2"}
When detect(ledger, current, now="2026-12-20T11:00:00Z",
    said={"march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]}, "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", "pA"]}}) is called
Then the claim's current_value is "2000"
And no discrepancy has kind value_conflict
And the claim gives a ("superseded", "accepted") discrepancy with values ["1000", "2000"] and suggested_check
  "pA gave 2000 on 2024-03-04, after 1000 on 2024-01-15. Confirm the earlier value no longer holds." (no names given,
  so the speaker labels itself)

When detect is called on the same ledger with said None
Then the claim's current_value is "1000" (no dates: the runs tie and "1000" is the smaller)
And the claim gives a ("value_conflict", "open") discrepancy with values ["1000", "2000"]

Given a third run r3 for "notes.txt" (hash "h3", started_at "2026-12-20T10:00:00Z") with
    o3 (r3, message_id None): attribute project "Project Alpha" attribute "cost" value "1500",
  and current also mapping "notes.txt" to "h3"
When detect is called with the said above
Then the claim's current_value is "2000" (an undated statement never replaces a dated one)
And the claim gives a ("value_conflict", "open") discrepancy with values ["1000", "1500", "2000"] and suggested_check
  "Values differ: 1000 / 1500 / 2000. Check the quoted evidence and resolve to one value. (notes.txt has no date)"

Given the first ledger only (o1 and o2)
When detect is called with said {"march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "january.eml": {"j1": ["2024-03-01T00:00:00Z", "month", "pA"]}}
Then the claim gives a ("value_conflict", "open") discrepancy with values ["1000", "2000"] (the same month is the same time)
And the claim's current_value is "1000" (the runs tie at the same time and "1000" is the smaller)

When detect is called with said {"march.eml": {"m1": ["2024-03-04T10:00:59Z", "time", "pA"]},
    "january.eml": {"j1": ["2024-03-04T10:00:01Z", "time", "pA"]}}
Then the claim gives a ("value_conflict", "open") discrepancy (the same minute is the same time)

When detect is called with said {"march.eml": {"m1": ["2024-03-04T10:01:00Z", "time", "pA"]},
    "january.eml": {"j1": ["2024-03-04T10:00:59Z", "time", "pA"]}}
Then no discrepancy has kind value_conflict and the claim's current_value is "2000"
```
