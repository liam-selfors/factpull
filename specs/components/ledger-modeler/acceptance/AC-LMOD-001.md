# AC-LMOD-001

Covers: R-LMOD-001
Kind: generated-test

```gherkin
Given a ledger (types.SimpleNamespace) with runs [{"run_id": "r1", "kind": "extract", "source_id": "s2", "content_hash": "h",
    "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "d1", "started_at": "2026-12-09T10:00:00Z"},
    the same with run_id "r2" and source_id "s1"], no observations and no events,
  and a detection (types.SimpleNamespace) with empty claims, values and discrepancies
When model_ledger(ledger, detection, reserved=["claim", "audit_event_2"]) is called
Then the model's entity type names are, in order, "extraction_run", "observation", "claim_2", "claim_value", "discrepancy",
  "discrepancy_observation", "audit_event", "open_discrepancy", "claim_join" and "claim_veto", each with source_ids ["s1", "s2"]
And "extraction_run" has fields run_id, kind, source_id, content_hash, model_name, prompt_version, output_digest (string)
  and pass_no (bigint) and started_at (timestamp_tz), in the interface's order, none nullable, primary_key ["run_id"]
And "claim_value" has primary_key ["claim_key", "value"] and "discrepancy_observation" ["discrepancy_id", "observation_id"]
And the "discrepancy" field status has accepted_values ["open", "accepted", "resolved"] and opened_at is nullable
And "open_discrepancy" has fields discrepancy_id, kind, entity_type, entity_name, subject, target_name, current_value,
  observed_values, support, runs, suggested_check, evidence and opened_at, in that order
And the relationships are, in order, observation_run_id (observation.run_id -> extraction_run.run_id),
  claim_value_claim_key (claim_value.claim_key -> claim_2.claim_key), discrepancy_claim_key (-> claim_2.claim_key),
  discrepancy_observation_discrepancy_id, discrepancy_observation_observation_id, open_discrepancy_discrepancy_id,
  claim_join_observation_id (claim_join.observation_id -> observation.observation_id) and
  claim_join_matched_observation_id (claim_join.matched_observation_id -> observation.observation_id), none nullable
And there are 10 batches, the first holding rows [["r1", "extract", "s2", "h", "m", "p", "1", "d1", "2026-12-09T10:00:00Z"],
  ["r2", "extract", "s1", "h", "m", "p", "1", "d1", "2026-12-09T10:00:00Z"]] and the others no rows, all with no provenance
```
