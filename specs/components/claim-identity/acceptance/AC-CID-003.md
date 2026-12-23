# AC-CID-003

Covers: R-CID-002
Kind: generated-test

```gherkin
Given a ledger (fact-ledger Ledger, events empty) of runs r1, r2, r3 of source "s" (started_at in that order) and observations,
  in this order, each {"observation_id", "run_id", "claim_key": claim_key(fact), "fact", "message_id": None}:
  o1 r1 entity decision "jog-dial for volume" (start 0, end 30); o2 r1 attribute decision "LCD screen" "value" = "very small";
  o3 r2 entity decision "jog-dial as volume control" (start 10, end 40); o4 r2 entity decision "jog dial for volume level"
  (start 50, end 60); o5 r2 attribute decision "LCD screen" "size" = "basic";
  o6 r3 entity decision "jog-dial for volume" (start 0, end 30)
  and an empty temporary ledger_dir
When assign(ledger, ledger_dir) is called
Then ids[o1] == claim_id(o1's observation_id), ids[o3] == ids[o1] (o3 scores 3 against o1, o4 only 2),
  ids[o4] == claim_id(o4's id), ids[o5] is new and differs from ids[o2], ids[o6] == ids[o1],
  keys[ids[o1]] is o1's claim_key, and joins holds one record: o3's, rule "match", matched o1's id
And claims.jsonl holds 6 lines in ledger order, o6's with rule "key" and matched o1's id,
  and o2's {"claim_id": ids[o2], "claim_key": <o2's key>, "matched": null, "observation_id": <o2's id>, "rule": "new"}
```
