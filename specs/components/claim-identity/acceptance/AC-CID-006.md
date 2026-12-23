# AC-CID-006

Covers: R-CID-003
Kind: generated-test

```gherkin
Given a ledger (fact-ledger Ledger, events empty) of runs r1 and r2 of source "s" (started_at in that order) and observations,
  in this order, each {"observation_id", "run_id", "claim_key": claim_key(fact), "fact", "message_id": None}:
  p1 r1 entity decision "ship on Friday" (start 0, end 14);
  q1 r2 entity decision "ship on Friday" (start 0, end 14); q2 r2 entity decision "hire a designer" (start 20, end 35);
  q3 r2 entity decision "ship on Friday" (start 0, end 14), a second observation of q1's claim_key in the same run;
  an empty temporary ledger_dir, assign(ledger, ledger_dir) called once, its result R and the bytes B of claims.jsonl
Then R.ids[q1] == R.ids[q3] == R.ids[p1], and B has 4 lines

When, for every n from 1 to len(B) - 1, claims.jsonl is cut to its first n bytes and assign(ledger, ledger_dir) is called
Then each call's result equals R and claims.jsonl's bytes equal B afterwards; in particular the cut after line 3, between
  q1's and q2's records and q3's, gives R.ids[q3] == R.ids[q1], not a new ID

When claims.jsonl is cut to its first line (p1's record, run r1 complete) and assign is called with a wrapper that records
  the bytes of claims.jsonl at the moment the file is first opened for appending
Then those bytes equal B's first line: r1's record is kept, not removed and written again
```
