# AC-CMATCH-001

Covers: R-CMATCH-001
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with no events whose runs (model "m", prompt_version "p") are r1 (source "s", content_hash "h",
    pass 1), r2 (source "s", content_hash "h", pass 2), r3 (source "s", content_hash "h0", pass 1) and rt (source "t",
    content_hash "h", pass 1),
  and whose observations, in this order, have facts in fp-records to_dict form (evidence source_id their run's source,
    quote "q", confidence 0.9, location {"start": a, "end": b} as given as a-b), claim_key from fact-ledger claim_key and
    message_id None:
    e1 (r1): entity open_question "Alembic for CSV tables", 0-60;
    e2 (r2): entity open_question "Alembic for changing CSV files", 30-60;
    e3 (r3): entity open_question "Alembic for changing CSV files", 500-540;
    e4 (r1): relationship open_question "Alembic for CSV tables" relation "raised_by" target person "Ann", 0-60;
    e5 (r1): entity risk "Delay", 0-60;  e6 (r2): entity open_question "Other question", 50-80;
    e7 (rt): entity open_question "Unrelated topic", 30-60;  e8 (r1): entity open_question "Second topic", 0-20;
    e9 (r3): entity open_question "Stale topic", 0-60;
    f1 (r1): entity decision "Ship Friday", 100-120;  f2 (r2): entity decision "Ship on Friday", 100-118
When canonicalize(ledger, {"s": "h", "t": "h"}, model=None) is called
Then the result's runs and events equal the ledger's, and it has 11 observations in the same order
And e1's result has raw_claim_key "entity|open_question|alembic for csv tables", claim_key and entity_key
  "entity|open_question|alembic for changing csv files", and target_key None
And e4's result has claim_key "relationship|open_question|alembic for changing csv files|raised_by|person|ann",
  entity_key "entity|open_question|alembic for changing csv files" and target_key "entity|person|ann"
And f2's result has claim_key "entity|decision|ship friday"
And for e2, e3, e5, e6, e7, e8, e9 and f1 the result's claim_key equals its raw_claim_key
And the input observation dicts have no "raw_claim_key" key

When same_span is called on locations 0-10 and 5-20, on 0-10 and 6-20, and on 0-10 and 10-20 (each as {"location": ...})
Then it returns True, False and False
```
