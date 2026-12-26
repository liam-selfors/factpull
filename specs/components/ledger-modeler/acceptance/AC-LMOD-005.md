# AC-LMOD-005

Covers: R-LMOD-001
Kind: generated-test

```gherkin
Given a ledger (types.SimpleNamespace) with no runs, observations or events, and a detection (types.SimpleNamespace) with
  empty claims, values and discrepancies
When model_ledger(ledger, detection) is called
Then, for each entity type, the list of (name, type, nullable) of its fields is exactly:
  observation: observation_id, run_id, claim_key, source_id string False; message_id string True; kind, entity_type,
    entity_name string False; attribute, value, relation, target_type, target_name string True; quote, location string False;
    confidence decimal(4,3) False; claim_id, stated_value, correction_id, entered_by string True;
  claim: claim_key, kind, entity_type, entity_name string False; subject, target_name, current_value string True;
    support, runs bigint False; first_seen, last_seen timestamp_tz False; claim_id, group_id string True; entered bigint False;
  claim_value: claim_key, value string False; observations bigint False; first_seen, last_seen timestamp_tz False;
  discrepancy: discrepancy_id, kind, claim_key, status, observed_values, source_ids, suggested_check string False;
    opened_at timestamp_tz True;
  discrepancy_observation: discrepancy_id, observation_id string False;
  audit_event: event_id string False; occurred_at timestamp_tz False; discrepancy_id, action, actor string False;
    note, value, fingerprint string True;
  open_discrepancy: discrepancy_id, kind, entity_type, entity_name string False; subject, target_name, current_value
    string True; observed_values string False; support, runs bigint False; suggested_check, evidence string False;
    opened_at timestamp_tz True;
  claim_join: observation_id, matched_observation_id, claim_id, claim_key, wording, matched_wording, quote,
    matched_quote string False;
  claim_veto: claim_key, other_claim_key, rule string False; confidence double False
And the primary keys are observation ["observation_id"], claim ["claim_key"], discrepancy ["discrepancy_id"],
  audit_event ["event_id"], open_discrepancy ["discrepancy_id"], claim_join ["observation_id"] and
  claim_veto ["claim_key", "other_claim_key"]
And only discrepancy.kind, discrepancy.status and claim_veto.rule (["cooccur", "kind", "quote"]) have accepted_values, discrepancy.kind's being ["unstable", "value_conflict",
  "superseded", "low_support", "dropped", "contradiction", "cross_source", "correction_conflict"]
```
