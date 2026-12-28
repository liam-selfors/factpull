# AC-DISC2-016

Covers: R-DISC2-006
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with one pass-1 run per source, model "m", prompt_version "p", started_at
    "2026-12-20T10:00:00Z": r1 for "a" (hash "ha") and r2 for "b" (hash "hb"),
  and observations (claim_key from fact-ledger claim_key, confidence 0.9):
    o1 (r1, message_id "a1", quote "The budget is 2,000."): attribute project "Alpha" attribute "cost" value "2000";
    o2 (r2, message_id "b1", quote "We used to budget 1,000 for it."): attribute project "Alpha" attribute "cost" value "1000"
  and no events, and current {"a": "ha", "b": "hb"}
When detect(ledger, current, now="2026-12-20T11:00:00Z",
    said={"a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]}, "b": {"b1": ["2024-06-01T10:00:00Z", "time", "pA"]}}) is called
Then the claim's current_value is "2000" (o2 is marked past, so it counts as undated)
And the claim gives a ("value_conflict", "open") discrepancy with suggested_check ending "(b gives it as a past figure)"

Given each of these quotes for o2 in turn, with o2's value as given, and o1 unchanged
Then the claim's current_value is as listed:
  | o2 quote                                  | o2 value | current_value | why                                      |
  | "It is 2,500 instead of 1,000 now."       | 2500     | 2500          | "instead of" comes before 1,000, not 2,500 |
  | "It is 2,500 instead of 1,000 now."       | 1000     | 2000          | 1,000 is marked past                      |
  | "Originally 1,000, now 2,500."            | 2500     | 2500          | "now" is between the phrase and 2,500     |
  | "Originally 1,000, now 2,500."            | 1000     | 2000          | 1,000 is marked past                      |
  | "The cost is no longer 1000."             | 1000     | 2000          | marked past                               |
  | "Previously the plan said 1000."          | 1000     | 2000          | three words between, none of them stops it |
  | "Previously we said it would cost 1000."  | 1000     | 1000          | more than three words between             |
  | "It used to be 1k."                       | 1000     | 1000          | the value is not found in the quote       |
  | "We used to say it is 1000."              | 1000     | 1000          | "is" stands between                       |

Given the first ledger again, but with o2's quote "The budget is 1,000." (so o2 is not marked past)
When detect is called with said {"a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]}, "b": {"b1": ["2099-01-01T00:00:00Z", "time", "pA"]}}
Then the claim's current_value is "2000"
And the claim gives a ("value_conflict", "open") discrepancy with suggested_check ending
  "(b has an impossible date 2099-01-01T00:00:00Z)"
When detect is called with "b1" said at ["1970-01-01T00:00:00Z", "time", "pA"]
Then the claim's current_value is "2000" and the suggested_check ends "(b has an impossible date 1970-01-01T00:00:00Z)"
When detect is called with "b1" said at ["2026-12-21T10:00:00Z", "time", "pA"] (within a day of now)
Then the claim's current_value is "1000" and there is no value_conflict
```
