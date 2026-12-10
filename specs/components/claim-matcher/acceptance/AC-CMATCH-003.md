# AC-CMATCH-003

Covers: R-CMATCH-003
Kind: generated-test

```gherkin
Given an empty temporary directory r, which has no gen subdirectory, and a ledger built with the Ledger class of the tool root's
  gen/fact-ledger/fact_ledger.py holding one run (source "s", content_hash "h") and one observation: an entity fact
  (fp-records to_dict form) for person "Ann", evidence source_id "s", location 0-3, quote "Ann", confidence 0.9,
  claim_key "entity|person|ann"
When canonicalize(ledger, {"s": "h"}, model=None, repo_root=r) is called
Then the result is an instance of that Ledger class (the tool root is the parent of the gen directory holding claim_matcher.py)
  and its observation has claim_key "entity|person|ann" and entity_key "entity|person|ann"
```
