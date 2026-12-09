# AC-LMOD-003

Covers: R-LMOD-002
Kind: generated-test

```gherkin
Given a ledger (types.SimpleNamespace) with no runs and no events, and observations
    p1 {"observation_id": "p1", "run_id": "r", "claim_key": "a|f", "message_id": None, "fact": an fp-records to_dict dict for
       attribute feature "Backlight" attribute "enabled" value True value_type "boolean", evidence source_id "s",
       location start 0 end 2, quote "on", confidence 1.0} and
    p2, the same with observation_id "p2" and value None
  and a detection (types.SimpleNamespace) with empty claims, values and discrepancies
When model_ledger(ledger, detection, reserved=["extraction_run", "extraction_run_2"]) is called
Then the first entity type is named "extraction_run_3", every entity type's source_ids is [], and the relationship
  observation_run_id points at extraction_run_3.run_id
And the observation rows' value cells are "true" and None, and their confidence cells are "1.0"
```
