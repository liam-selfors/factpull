# AC-REPORT-003

Covers: R-REPORT-002
Kind: generated-test

```gherkin
Given a workspace w whose factpull.toml sets output.duckdb_path to a DuckDB file in which the test created, in schema main:
  extraction_run (run_id, source_id, content_hash, model_name, prompt_version VARCHAR, started_at TIMESTAMPTZ) with rows
    ("r0", "a.vtt", "h0", "m", "p1", 2026-12-10 10:00:00+00), ("r1", "a.vtt", "h1", "m", "p1", 2026-12-18 10:00:00+00) and
    ("r2", "b.docx", "h2", "m", "p1", 2026-12-19 09:00:00+00);
  message (message_id, conversation_id VARCHAR, sent_at TIMESTAMPTZ) with rows ("a.vtt#0", "c1", 2026-12-01 09:00:00+00),
    ("a.vtt#1", "c1", 2026-12-16 09:00:00+00), ("a.vtt#2", "c1", 2026-12-16 09:05:00+00), ("a.vtt#3", "c1", 2026-12-16 09:10:00+00),
    ("a.vtt#5", "c1", NULL) and ("b.docx#4", "c2", NULL);
  conversation (conversation_id VARCHAR, started_at TIMESTAMPTZ) with rows ("c1", 2026-12-01 08:00:00+00) and ("c2", NULL);
  claim (claim_key, kind, entity_type, entity_name, subject, target_name, current_value VARCHAR, support BIGINT, first_seen TIMESTAMPTZ)
    with these rows in this order, first_seen 2026-12-18 10:00:00+00 unless given:
    ("kd1", "entity", "decision", "Plastic case", NULL, NULL, "true", 1),
    ("ka1", "attribute", "decision", "plastic  case", "colour", NULL, "yellow", 1),
    ("kr1", "relationship", "decision", "Plastic case", "decided_by", "Jane", "true", 1),
    ("kd2", "entity", "decision", "Rubber case", NULL, NULL, "true", 1),
    ("ks", "relationship", "decision", "Plastic case", "supersedes", "rubber case", "true", 1),
    ("kd3", "entity", "decision", "Old idea", NULL, NULL, "true", 0),
    ("kd4", "entity", "decision", "Ship in March", NULL, NULL, "true", 1, first_seen 2026-12-19 09:00:00+00),
    ("kd5", "entity", "decision", "Kickoff venue", NULL, NULL, "true", 1),
    ("ki1", "entity", "action_item", "Send the quote", NULL, NULL, "true", 1),
    ("kio", "relationship", "action_item", "Send the quote", "owned_by", "Sam", "true", 1),
    ("kdue", "attribute", "action_item", "Send the quote", "due_date", NULL, "2026-12-18", 1),
    ("ki2", "entity", "action_item", "Order samples", NULL, NULL, "true", 1),
    ("kst", "attribute", "action_item", "Order samples", "status", NULL, "Done", 1),
    ("ki3", "entity", "action_item", "Book the room", NULL, NULL, "true", 1);
  observation (observation_id, run_id, claim_key, source_id, message_id, location, quote VARCHAR, confidence DECIMAL(4,3)) with rows
    ("o00", "r0", "kd1", "a.vtt", "a.vtt#1", "chars 0-25", "We'll use a plastic case.", 0.4),
    ("o01", "r1", "kd1", "a.vtt", "a.vtt#1", "chars 0-25", "We'll use a plastic case.", 0.95),
    ("o02", "r1", "ka1", "a.vtt", "a.vtt#1", "chars 30-36", "yellow", 0.6),
    ("o03", "r1", "kr1", "a.vtt", "a.vtt#1", "chars 40-52", "Jane decided", 0.9),
    ("o04", "r1", "kd2", "a.vtt", "a.vtt#1", "chars 60-66", "rubber", 0.9),
    ("o05", "r1", "ks", "a.vtt", "a.vtt#1", "chars 70-80", "not rubber", 0.9),
    ("o07", "r2", "kd4", "b.docx", "b.docx#4", "chars 0-13", "Ship in March", 0.65),
    ("o08", "r1", "kd5", "a.vtt", "a.vtt#0", "chars 0-20", "Kickoff at the depot", 0.9),
    ("o09", "r1", "ki1", "a.vtt", "a.vtt#2", "chars 0-23", "Sam will send the quote", 0.9),
    ("o10", "r1", "kio", "a.vtt", "a.vtt#2", "chars 0-3", "Sam", 0.9),
    ("o11", "r1", "kdue", "a.vtt", "a.vtt#2", "chars 24-35", "by the 18th", 0.55),
    ("o12", "r1", "ki2", "a.vtt", "a.vtt#3", "chars 0-13", "order samples", 0.9),
    ("o13", "r1", "kst", "a.vtt", "a.vtt#3", "chars 14-18", "done", 0.9) and
    ("o14", "r1", "ki3", "a.vtt", "a.vtt#5", "chars 30-43", "book the room", 0.9);
  discrepancy (discrepancy_id, kind, claim_key, status VARCHAR) with rows ("x1", "value_conflict", "ka1", "open"),
    ("x2", "unstable", "ki2", "open"), ("x3", "unstable", "kd4", "open") and ("x4", "unstable", "kd1", "resolved")
And fact-ledger append(<w>/.factpull/ledger, [], [], events) was called with two events, each with the keys event_id, at,
  discrepancy_id, action, actor, note, value and fingerprint: one for "x3" with action "accepted" and one for "x4" with
  action "reopened"
When main(["report", "--json", "--workspace", w], now="2026-12-21T12:00:00Z") is called
Then it returns 0 and stdout is exactly json.dumps(report, ensure_ascii=False, indent=2) + "\n", where report["since"] is
  "2026-12-15", report["until"] is "2026-12-21", report["decisions"][0] is
  {"claim_key": "kd1", "name": "Plastic case", "date": "2026-12-16", "date_source": "said",
   "attributes": [{"name": "colour", "value": "yellow"}], "decided_by": ["Jane"], "open_discrepancies": ["x1", "x4"],
   "evidence": [{"observation_id": "o01", "source_id": "a.vtt", "message_id": "a.vtt#1", "location": "chars 0-25",
                 "quote": "We'll use a plastic case.", "confidence": 0.95}]},
  report["decisions"][1]["date_source"] is "first_read", and report["action_items"][0] is
  {"claim_key": "ki1", "name": "Send the quote", "date": "2026-12-16", "date_source": "said", "owner": "Sam",
   "due": "2026-12-18", "status": None, "overdue": True, "new": True, "open_discrepancies": [],
   "evidence": [{"observation_id": "o09", "source_id": "a.vtt", "message_id": "a.vtt#2", "location": "chars 0-23",
                 "quote": "Sam will send the quote", "confidence": 0.9}]}
And the keys of report, of each decision, item and evidence dict are in exactly the orders shown

When main(["report", "--json", "--since", "2026-12-01", "--until", "2026-12-07", "--workspace", w]) is called
Then report["decisions"] holds one decision, named "Kickoff venue" with date "2026-12-01", and report["action_items"]
  holds one item, named "Book the room" with date "2026-12-01", "new" True and "overdue" False

When main(["report", "--json", "--until", "2026-12-07", "--workspace", w]) is called
Then report["since"] is "2026-12-01" and report["until"] is "2026-12-07"

When main(["report", "--since", "2026-12-15", "--workspace", w], now="2026-12-30T00:00:00Z") is called
Then stdout's first line is "Decisions and open action items, 2026-12-15 to 2026-12-21"

When main(["report", "--since", "2026-11-01", "--until", "2026-11-07", "--workspace", w]) is called
Then stdout is exactly 'Decisions and open action items, 2026-11-01 to 2026-11-07\n\nDecisions (0)\n- none\n\n'
  'Open action items (0)\n- none\n'
```
