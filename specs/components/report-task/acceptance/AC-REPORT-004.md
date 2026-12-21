# AC-REPORT-004

Covers: R-REPORT-003
Kind: generated-test

```gherkin
Given a workspace w whose factpull.toml sets output.duckdb_path to a DuckDB file in which the test created, in schema main
  (all columns VARCHAR except started_at, first_seen TIMESTAMPTZ, support BIGINT, confidence DECIMAL(4,3)):
  extraction_run (run_id, source_id, content_hash, model_name, prompt_version, started_at):
    ("r0", "a.vtt", "h0", "m", "p", 2026-12-10 10:00+00), ("r1", "a.vtt", "h1", "m", "p", 2026-12-18 10:00+00),
    ("r2", "b.docx", "h2", "m", "p", 2026-12-19 09:00+00);
  claim (claim_key, kind, entity_type, entity_name, subject, target_name, current_value, support, first_seen), each with
    first_seen 2026-12-18 10:00+00: ("kd1", "entity", "decision", "Plastic case", NULL, NULL, "true", 1),
    ("ka1", "attribute", "decision", "plastic  case", "colour", NULL, "yellow", 1),
    ("kr1", "relationship", "decision", "Plastic case", "decided_by", "Jane", "true", 1),
    ("kd3", "entity", "decision", "Old idea", NULL, NULL, "true", 0),
    ("kd4", "entity", "decision", "Ship in March", NULL, NULL, "true", 1),
    ("kdue", "attribute", "action_item", "Send the quote", "due_date", NULL, "2026-12-18", 1);
  observation (observation_id, run_id, claim_key, source_id, message_id, location, quote, confidence):
    ("o00", "r0", "kd1", "a.vtt", "m1", "chars 0-5", "Plastic", 0.4), ("o01", "r1", "kd1", "a.vtt", "m1", "chars 0-5", "Plastic", 0.95),
    ("o02", "r1", "ka1", "a.vtt", "m1", "chars 6-12", "yellow", 0.6), ("o03", "r1", "kr1", "a.vtt", "m1", "chars 13-17", "Jane", 0.62),
    ("o04", "r1", "kr1", "a.vtt", NULL, "chars 20-24", "Jane", 0.5), ("o05", "r0", "kd3", "a.vtt", "m1", "chars 30-33", "old", 0.3),
    ("o07", "r2", "kd4", "b.docx", "m4", "chars 0-5", "March", 0.65), ("o11", "r1", "kdue", "a.vtt", "m2", "chars 6-9", "18th", 0.55);
  discrepancy (discrepancy_id, kind, claim_key, status) with no rows
When main(["review", "--workspace", w]) is called
Then it returns 0, stderr is empty, and stdout is exactly
  'kdue  0.55  attribute  action_item "Send the quote" due_date = 2026-12-18\n'
  '  evidence: a.vtt [message m2] 0.55: "18th"\n'
  'ka1  0.60  attribute  decision "plastic  case" colour = yellow\n'
  '  evidence: a.vtt [message m1] 0.60: "yellow"\n'
  'kr1  0.62  relationship  decision "Plastic case" decided_by -> "Jane"\n'
  '  evidence: a.vtt [message m1] 0.62: "Jane"\n'
  '  evidence: a.vtt [chars 20-24] 0.50: "Jane"\n'
  'kd4  0.65  entity  decision "Ship in March"\n'
  '  evidence: b.docx [message m4] 0.65: "March"\n'
  '4 claims to review (best confidence below 0.7)\n'

When main(["review", "--below", "0.6", "--workspace", w]) is called
Then stdout's first line starts with "kdue  0.55" and its last line is "1 claim to review (best confidence below 0.6)"

When main(["review", "--json", "--below", "0.58", "--workspace", w]) is called
Then it returns 0 and stdout is exactly json.dumps(items, ensure_ascii=False, indent=2) + "\n" where items is
  [{"claim_key": "kdue", "kind": "attribute", "entity_type": "action_item", "entity_name": "Send the quote",
    "subject": "due_date", "target_name": None, "current_value": "2026-12-18", "confidence": 0.55,
    "evidence": [{"observation_id": "o11", "source_id": "a.vtt", "message_id": "m2", "location": "chars 6-9",
                  "quote": "18th", "confidence": 0.55}]}]
And the keys of items[0] and of its evidence dict are in exactly the order shown

When main(["review", "--below", "0.5", "--workspace", w]) is called
Then stdout is exactly "0 claims to review (best confidence below 0.5)\n"
```
