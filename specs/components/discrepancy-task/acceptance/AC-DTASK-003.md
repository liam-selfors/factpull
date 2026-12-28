# AC-DTASK-003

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
When main(["discrepancies", "--json", "--kind", "value_conflict", "--workspace", w]) is called
Then it returns 0 and stdout is exactly json.dumps(items, ensure_ascii=False, indent=2) + "\n" where items is
  [{"discrepancy_id": "d1", "kind": "value_conflict", "status": "open", "claim_key": "k1", "entity_type": "decision",
    "entity_name": "Case", "subject": "material", "target_name": None, "current_value": "plastic",
    "values": ["plastic", "rubber"], "source_ids": ["a.vtt", "b.docx"], "suggested_check": "Values differ.",
    "opened_at": <the opened_at value read back from DuckDB>.isoformat(), "support": 2, "runs": 2,
    "evidence": [{"observation_id": "o1", "source_id": "a.vtt", "message_id": "a.vtt#3", "location": "chars 0-7",
                  "quote": "Plastic.", "confidence": 0.9, "entered_by": None},
                 {"observation_id": "o2", "source_id": "b.docx", "message_id": None, "location": "chars 5-11",
                  "quote": "rubber", "confidence": 0.8, "entered_by": None}]}]
And the keys of items[0] and of each evidence dict are in exactly the order shown

When main(["discrepancies", "--json", "--kind", "dropped", "--workspace", w]) is called
Then stdout is "[]\n"
```
