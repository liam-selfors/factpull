# AC-DTASK-002

Covers: R-DTASK-002
Kind: generated-test

```gherkin
Given a workspace w whose factpull.toml sets output.duckdb_path to a DuckDB file in which the test created, in schema main:
  claim (claim_key, kind, entity_type, entity_name, subject, target_name, current_value VARCHAR, support BIGINT, runs BIGINT)
    with rows ("k1", "attribute", "decision", "Case", "material", NULL, "plastic", 2, 2) and
    ("k2", "entity", "risk", "Yellow", NULL, NULL, "true", 1, 2);
  discrepancy (discrepancy_id, kind, claim_key, status, observed_values, source_ids, suggested_check VARCHAR, opened_at TIMESTAMPTZ)
    with rows ("d1", "value_conflict", "k1", "open", "plastic / rubber", "a.vtt, b.docx", "Values differ.", 2026-12-20 10:00:00+00),
    ("d2", "unstable", "k2", "open", "true", "a.vtt", "Seen in 1 of 2 passes.", 2026-12-20 09:00:00+00) and
    ("d3", "superseded", "k1", "accepted", "plastic / rubber", "a.vtt", "Confirm.", NULL);
  observation (observation_id, source_id, message_id, location, quote VARCHAR, confidence DECIMAL(4,3)) with rows
    ("o1", "a.vtt", "a.vtt#3", "chars 0-7", "Plastic.", 0.9), ("o2", "b.docx", NULL, "chars 5-11", "rubber", 0.8) and
    ("o3", "a.vtt", "a.vtt#9", "chars 9-15", "yellow", 0.6);
  discrepancy_observation (discrepancy_id, observation_id VARCHAR) with rows ("d1", "o2"), ("d1", "o1"), ("d2", "o3") and ("d3", "o1")
And w has no .factpull/ledger directory unless stated
When main(["discrepancies", "--workspace", w]) is called
Then it returns 0, stderr is empty, and stdout is exactly
  'd2  unstable  open  risk "Yellow"\n  values: true\n  check: Seen in 1 of 2 passes.\n'
  '  evidence: a.vtt [message a.vtt#9]: "yellow"\n'
  'd1  value_conflict  open  decision "Case" material\n  values: plastic / rubber\n  check: Values differ.\n'
  '  evidence: a.vtt [message a.vtt#3]: "Plastic."\n  evidence: b.docx [chars 5-11]: "rubber"\n2 discrepancies\n'

When main(["discrepancies", "--kind", "value_conflict", "--workspace", w]) is called
Then stdout's first line starts with "d1  value_conflict  open" and its last line is "1 discrepancy"

Given fact-ledger append(<w>/.factpull/ledger, [], [], [{"event_id": "e1", "at": "2026-12-20T11:00:00Z",
  "discrepancy_id": "d1", "action": "resolved", "actor": default_actor(), "note": None, "value": "plastic",
  "fingerprint": "plastic|rubber"}])
When main(["discrepancies", "--all", "--workspace", w]) is called
Then the first lines of its three blocks start with "d2  unstable  open", "d1  value_conflict  resolved" and
  "d3  superseded  accepted", in that order, and its last line is "3 discrepancies (all statuses)"

When main(["discrepancies", "--workspace", w]) is called
Then stdout's only block is d2's and its last line is "1 discrepancy"
```
