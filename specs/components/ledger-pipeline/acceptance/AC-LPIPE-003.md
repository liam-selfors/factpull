# AC-LPIPE-003

Covers: R-LPIPE-003
Kind: generated-test

```gherkin
Given an empty temporary directory r, which has no gen subdirectory, and an empty temporary directory d
When record_and_detect([], {}, ledger_dir=d/"led", model_name=None, now="2026-12-09T11:00:00Z", repo_root=r) is called
Then it returns runs_added 0, observations_added 0, open 0, accepted 0, resolved 0 and open_by_kind {}, and its model is an
  instance of the LogicalModel class in the tool root's gen/fp-records/fp_records.py (the tool root is the parent of the gen
  directory holding ledger_pipeline.py)

When the same call is made again
Then its result == the first result is True, and != LedgerBuild with open 1 and every other field the same is True

When LEDGER_TABLES is read
Then it equals the FIXED tuple of the tool root's gen/ledger-modeler/ledger_modeler.py followed by the FIXED tuple of
  gen/party-resolver/party_resolver.py
```
