# AC-REPORT-002

Covers: R-REPORT-002
Kind: generated-test

```gherkin
Given a workspace w whose factpull.toml sets output.duckdb_path to a DuckDB file in which the test created, in schema main
  (all columns VARCHAR except started_at, sent_at, first_seen TIMESTAMPTZ, support BIGINT, confidence DECIMAL(4,3)):
  extraction_run (run_id, source_id, content_hash, model_name, prompt_version, started_at):
    ("r0", "a.vtt", "h0", "m", "p", 2026-12-10 10:00+00), ("r1", "a.vtt", "h1", "m", "p", 2026-12-18 10:00+00),
    ("r2", "b.docx", "h2", "m", "p", 2026-12-19 09:00+00);
  message (message_id, conversation_id, sent_at): ("m0", "c1", 2026-12-01 09:00+00), ("m1", "c1", 2026-12-16 09:00+00),
    ("m4", "c2", NULL);
  conversation (conversation_id, started_at): ("c1", 2026-12-01 08:00+00), ("c2", NULL);
  claim (claim_key, kind, entity_type, entity_name, subject, target_name, current_value, support, first_seen), in this order,
    first_seen 2026-12-18 10:00+00 unless given: ("kd1", "entity", "decision", "Plastic case", NULL, NULL, "true", 1),
    ("ka1", "attribute", "decision", "plastic  case", "colour", NULL, "yellow", 1),
    ("kr1", "relationship", "decision", "Plastic case", "decided_by", "Jane", "true", 1),
    ("kd2", "entity", "decision", "Rubber case", NULL, NULL, "true", 1),
    ("ks", "relationship", "decision", "Plastic case", "supersedes", "rubber case", "true", 1),
    ("kd3", "entity", "decision", "Old idea", NULL, NULL, "true", 0),
    ("kd4", "entity", "decision", "Ship in March", NULL, NULL, "true", 1, 2026-12-19 09:00+00),
    ("kd5", "entity", "decision", "Kickoff venue", NULL, NULL, "true", 1);
  observation (observation_id, run_id, claim_key, source_id, message_id, location, quote, confidence):
    ("o00", "r0", "kd1", "a.vtt", "m1", "chars 0-5", "Plastic", 0.4), ("o01", "r1", "kd1", "a.vtt", "m1", "chars 0-5", "Plastic", 0.95),
    ("o02", "r1", "ka1", "a.vtt", "m1", "chars 6-12", "yellow", 0.6), ("o03", "r1", "kr1", "a.vtt", "m1", "chars 13-17", "Jane", 0.9),
    ("o04", "r1", "kd2", "a.vtt", "m1", "chars 18-24", "rubber", 0.9), ("o05", "r1", "ks", "a.vtt", "m1", "chars 25-28", "not", 0.9),
    ("o07", "r2", "kd4", "b.docx", "m4", "chars 0-5", "March", 0.65), ("o08", "r1", "kd5", "a.vtt", "m0", "chars 0-7", "Kickoff", 0.9);
  discrepancy (discrepancy_id, kind, claim_key, status): ("x1", "value_conflict", "ka1", "open"),
    ("x3", "unstable", "kd4", "open"), ("x4", "unstable", "kd1", "resolved")
And the ledger at <w>/.factpull/ledger holds two events: "x3" with action "accepted", then "x4" with action "reopened"
When main(["report", "--workspace", w], now="2026-12-21T12:00:00Z") is called
Then it returns 0, stderr is empty, and stdout is exactly
  'Decisions and open action items, 2026-12-15 to 2026-12-21\n\nDecisions (2)\n'
  '- 2026-12-16  Plastic case (colour: yellow), decided by Jane\n    "Plastic" a.vtt [message m1]\n'
  '    open discrepancies: x1, x4\n- 2026-12-19 (first read)  Ship in March\n    "March" b.docx [message m4]\n'
  '\nOpen action items (0)\n- none\n'

When main(["report", "--json", "--since", "2026-12-01", "--workspace", w]) is called
Then json.loads(stdout) has since "2026-12-01", until "2026-12-07", action_items [], and decisions holding one dict, with
  keys in this order: {"claim_key": "kd5", "name": "Kickoff venue", "date": "2026-12-01", "date_source": "said",
  "attributes": [], "decided_by": [], "open_discrepancies": [], "evidence": [{"observation_id": "o08", "source_id": "a.vtt",
  "message_id": "m0", "location": "chars 0-7", "quote": "Kickoff", "confidence": 0.9}], "also_worded_as": []}
And stdout is exactly json.dumps(json.loads(stdout), ensure_ascii=False, indent=2) + "\n"
```
