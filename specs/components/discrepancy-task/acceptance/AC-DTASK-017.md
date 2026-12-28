# AC-DTASK-017

Covers: R-DTASK-002
Kind: generated-test

```gherkin
Given a workspace w whose factpull.toml sets output.duckdb_path to a DuckDB file in which the test created, in schema main:
  claim (claim_key, kind, entity_type, entity_name, subject, target_name, current_value VARCHAR, support BIGINT, runs BIGINT)
    with the row ("k1", "attribute", "project", "Lighthouse", "budget", NULL, "48000", 3, 2);
  discrepancy (discrepancy_id, kind, claim_key, status, observed_values, source_ids, suggested_check VARCHAR, opened_at TIMESTAMPTZ)
    with the row ("d1", "value_conflict", "k1", "open", "$48000 / 47000", "m.mbox", "Values differ.", 2026-12-20 10:00:00+00);
  observation (observation_id, source_id, message_id, location, quote VARCHAR, confidence DECIMAL(4,3), entered_by VARCHAR)
    with rows ("o1", "m.mbox", "<m1>", "chars 0-40", "The budget is $48,000.", 0.9, NULL),
    ("o2", "m.mbox", "<m1>", "chars 0-40", "The budget is $48,000.", 0.8, NULL) (the second pass's reading of it),
    ("o3", "m.mbox", "<m2>", "chars 50-70", "It is $48,000.", 0.9, NULL) and
    ("o4", "m.mbox", "<m1>", NULL, "The budget is $48,000.", 1.0, "person:ann") (a statement a person entered);
  discrepancy_observation (discrepancy_id, observation_id VARCHAR) with rows ("d1", "o1"), ("d1", "o2"), ("d1", "o3") and
    ("d1", "o4")
And w has no .factpull/ledger directory
When main(["discrepancies", "--workspace", w]) is called
Then it returns 0, stderr is empty, and stdout is exactly
  'd1  value_conflict  open  project "Lighthouse" budget\n  values: $48000 / 47000\n  check: Values differ.\n'
  '  evidence: m.mbox [message <m1>]: "The budget is $48,000."\n'
  '  evidence: m.mbox [message <m2>]: "It is $48,000."\n'
  '  evidence: m.mbox [message <m1>]: "The budget is $48,000."  (entered by person:ann)\n1 discrepancy\n'
When main(["discrepancies", "--json", "--workspace", w]) is called
Then its one item's evidence has three dicts, with observation_ids "o1", "o3" and "o4", entered_by None, None and
  "person:ann"
```
