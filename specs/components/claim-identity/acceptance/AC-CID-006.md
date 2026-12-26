# AC-CID-006

Covers: R-CID-004
Kind: generated-test

```gherkin
Given a ledger directory d whose claims.jsonl registers, in this order, IDs "g", "h" and "k" (one "new" record each)
  and which has no groups.jsonl
When name_groups([["g"], ["h"], ["k"]], d, now="t1") is called
Then it returns {"g": "g", "h": "h", "k": "k"} and d has no groups.jsonl

When name_groups([["h", "g"], ["k"]], d, now="t2") is called
Then it returns {"h": "g", "g": "g", "k": "k"} (the older ID names the joined claim)
And groups.jsonl holds exactly one line, {"at": "t2", "claim_id": "h", "group": "g"}

When name_groups([["g"], ["h"], ["k"]], d, now="t3") is called (the join is undone)
Then it returns {"g": "g", "h": "h", "k": "k"} and groups.jsonl gains exactly {"at": "t3", "claim_id": "h", "group": "h"}

Given instead groups.jsonl as after t2 (h named "g")
When name_groups([["h"], ["k"]], d, now="t4") is called ("g" is no longer observed)
Then it returns {"h": "g", "k": "k"} and groups.jsonl is unchanged

Given instead groups.jsonl holding h and k both named "g"
When name_groups([["k"], ["h"]], d, now="t5") is called
Then it returns {"h": "g", "k": "k"} (h is older, so its part keeps "g"; k takes its own ID)
And groups.jsonl gains exactly {"at": "t5", "claim_id": "k", "group": "k"}

When name_groups([["x"]], d, now="t6") is called
Then it raises RegistryError whose message ends "claim x is not registered"

Given groups.jsonl whose last line is cut off, '{"at": "t2", "claim'
When name_groups([["g"], ["h"], ["k"]], d, now="t7") is called
Then that line is removed, the call returns {"g": "g", "h": "h", "k": "k"}, and nothing is printed

When name_groups([["g", "h"], ["h"]], d, now="t8") is called
Then it raises ValueError whose message is "claim h is in two groups", and groups.jsonl is unchanged
```
