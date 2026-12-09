# AC-LMOD-004

Covers: R-LMOD-003
Kind: generated-test

```gherkin
Given an empty temporary directory r, which has no gen subdirectory, a ledger (types.SimpleNamespace) with no runs,
  observations or events, and a detection (types.SimpleNamespace) with empty claims, values and discrepancies
When model_ledger(ledger, detection, repo_root=r) is called
Then the model is an instance of the LogicalModel class in the tool root's gen/fp-records/fp_records.py and each batch is an
  instance of the RowBatch class in gen/record-loader/record_loader.py (the tool root is the parent of the gen directory
  holding ledger_modeler.py)
```
