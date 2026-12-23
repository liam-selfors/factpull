# AC-REPORT-003

Covers: R-REPORT-002
Kind: generated-test

```gherkin
Given a workspace w whose factpull.toml sets output.duckdb_path to a DuckDB file in which the test created, in schema main
  (all columns VARCHAR except started_at, sent_at, first_seen TIMESTAMPTZ, support BIGINT, confidence DECIMAL(4,3)):
  extraction_run (run_id, source_id, content_hash, model_name, prompt_version, started_at): ("r1", "a.vtt", "h1", "m", "p", 2026-12-18 10:00+00);
  message (message_id, conversation_id, sent_at): ("m2", "c1", 2026-12-16 09:05+00), ("m3", "c1", 2026-12-16 09:10+00),
    ("m5", "c1", NULL), ("m6", "c1", 2026-12-17 09:00+00);
  conversation (conversation_id, started_at): ("c1", 2026-12-01 08:00+00);
  claim (claim_key, kind, entity_type, entity_name, subject, target_name, current_value, support, first_seen), in this order,
    each with first_seen 2026-12-18 10:00+00: ("ki1", "entity", "action_item", "Send the quote", NULL, NULL, "true", 1),
    ("kio", "relationship", "action_item", "Send the quote", "owned_by", "Sam", "true", 1),
    ("kdue", "attribute", "action_item", "Send the quote", "due_date", NULL, "2026-12-18", 1),
    ("ki2", "entity", "action_item", "Order samples", NULL, NULL, "true", 1),
    ("kst", "attribute", "action_item", "Order samples", "status", NULL, "Done", 1),
    ("ki3", "entity", "action_item", "Book the room", NULL, NULL, "true", 1),
    ("ki4", "entity", "action_item", "Print labels", NULL, NULL, "true", 1),
    ("kow", "attribute", "action_item", "Print labels", "owner", NULL, "Ana", 1),
    ("kd4", "attribute", "action_item", "Print labels", "due_date", NULL, "2027-01-05", 1),
    ("ks4", "attribute", "action_item", "Print labels", "status", NULL, "blocked", 1);
  observation (observation_id, run_id, claim_key, source_id, message_id, location, quote, confidence):
    ("o09", "r1", "ki1", "a.vtt", "m2", "chars 0-5", "quote", 0.9), ("o10", "r1", "kio", "a.vtt", "m2", "chars 0-3", "Sam", 0.9),
    ("o11", "r1", "kdue", "a.vtt", "m2", "chars 6-9", "18th", 0.9), ("o12", "r1", "ki2", "a.vtt", "m3", "chars 0-5", "order", 0.9),
    ("o13", "r1", "kst", "a.vtt", "m3", "chars 6-10", "done", 0.9), ("o14", "r1", "ki3", "a.vtt", "m5", "chars 0-4", "room", 0.9),
    ("o15", "r1", "ki4", "a.vtt", "m6", "chars 0-6", "labels", 0.9), ("o16", "r1", "kow", "a.vtt", "m6", "chars 7-10", "Ana", 0.9),
    ("o17", "r1", "kd4", "a.vtt", "m6", "chars 11-14", "Jan", 0.9), ("o18", "r1", "ks4", "a.vtt", "m6", "chars 15-22", "blocked", 0.9);
  discrepancy (discrepancy_id, kind, claim_key, status): ("x2", "unstable", "kow", "open")
And w has no .factpull/ledger directory
When main(["report", "--workspace", w], now="2026-12-21T12:00:00Z") is called
Then it returns 0, stderr is empty, and stdout is exactly
  'Decisions and open action items, 2026-12-15 to 2026-12-21\n\nDecisions (0)\n- none\n\n'
  'Open action items (3, 1 overdue)\n'
  '- Send the quote  owner: Sam  due: 2026-12-18  OVERDUE  NEW\n    "quote" a.vtt [message m2]\n'
  '- Print labels  owner: Ana  due: 2027-01-05  status: blocked  NEW\n    "labels" a.vtt [message m6]\n'
  '    open discrepancies: x2\n'
  '- Book the room  owner: -  due: -\n    "room" a.vtt [message m5]\n'

When main(["report", "--json", "--until", "2026-12-16", "--workspace", w]) is called
Then json.loads(stdout)["since"] is "2026-12-10", and its action_items, in order, are named "Send the quote" and
  "Book the room", the first with keys in this order and values {"claim_key": "ki1", "name": "Send the quote",
  "date": "2026-12-16", "date_source": "said", "owner": "Sam", "due": "2026-12-18", "status": None, "overdue": False,
  "new": True, "open_discrepancies": [], "evidence": [{"observation_id": "o09", "source_id": "a.vtt", "message_id": "m2",
  "location": "chars 0-5", "quote": "quote", "confidence": 0.9}], "also_worded_as": []}

When main(["report", "--since", "2026-11-01", "--until", "2026-11-07", "--workspace", w]) is called
Then stdout is exactly 'Decisions and open action items, 2026-11-01 to 2026-11-07\n\nDecisions (0)\n- none\n\n'
  'Open action items (0)\n- none\n'
```
