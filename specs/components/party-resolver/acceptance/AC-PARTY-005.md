# AC-PARTY-005

Covers: R-PARTY-004
Kind: generated-test

```gherkin
Given an empty temporary directory r, which has no gen subdirectory
When resolve_parties([], [], [], repo_root=r) is called
Then its model is an instance of the LogicalModel class in the tool root's gen/fp-records/fp_records.py, each batch is an
  instance of the RowBatch class in gen/record-loader/record_loader.py, and parties is []
  (the tool root is the parent of the gen directory holding party_resolver.py)
```
