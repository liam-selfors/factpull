# AC-REPORT-005

Covers: R-REPORT-004, R-REPORT-001
Kind: generated-test

```gherkin
Given a workspace w whose factpull.toml sets output.duckdb_path to a DuckDB file in which the test created, in schema main:
  extraction_run (run_id, source_id, content_hash, model_name, prompt_version VARCHAR, started_at TIMESTAMPTZ) with rows
    ("r0", "a.vtt", "h0", "m", "p1", 2026-12-10 10:00:00+00), ("r1", "a.vtt", "h1", "m", "p1", 2026-12-18 10:00:00+00) and
    ("r2", "b.docx", "h2", "m", "p1", 2026-12-19 09:00:00+00);
  message (message_id, conversation_id VARCHAR, sent_at TIMESTAMPTZ) with rows ("a.vtt#1", "c1", 2026-12-09 10:00:00+00),
    ("a.vtt#2", "c1", 2026-12-16 09:00:00+00) and ("b.docx#4", "c2", NULL);
  conversation (conversation_id VARCHAR, started_at TIMESTAMPTZ) with rows ("c1", 2026-12-09 09:00:00+00) and ("c2", NULL);
  claim (claim_key, kind, entity_type, entity_name, subject, target_name, current_value VARCHAR, support BIGINT, first_seen TIMESTAMPTZ)
    with these rows in this order, each with first_seen 2026-12-10 10:00:00+00:
    ("kd", "entity", "decision", "Plastic case", NULL, NULL, "true", 1),
    ("ka", "attribute", "decision", "Plastic case", "colour", NULL, "yellow", 1),
    ("kr", "relationship", "decision", "Plastic case", "decided_by", "Jane", "true", 1),
    ("km", "entity", "decision", "Metal case", NULL, NULL, "true", 1),
    ("ks", "relationship", "decision", "Metal case", "supersedes", "plastic case", "true", 1);
  observation (observation_id, run_id, claim_key, source_id, message_id, location, value, target_name, quote VARCHAR,
    confidence DECIMAL(4,3)) with rows
    ("o1", "r0", "ka", "a.vtt", "a.vtt#1", "chars 0-4", "blue", NULL, "blue", 0.9),
    ("o2", "r1", "ka", "a.vtt", "a.vtt#2", "chars 0-6", "yellow", NULL, "yellow", 0.9),
    ("o3", "r1", "ka", "a.vtt", "a.vtt#2", "chars 0-6", "yellow", NULL, "yellow", 0.8),
    ("o4", "r2", "ka", "b.docx", "b.docx#4", "chars 9-14", "green", NULL, "green", 0.7),
    ("o5", "r1", "kr", "a.vtt", "a.vtt#2", "chars 10-14", NULL, "Jane", "Jane", 0.9),
    ("o6", "r1", "kd", "a.vtt", "a.vtt#2", "chars 0-12", NULL, NULL, "plastic case", 0.9),
    ("o7", "r1", "km", "a.vtt", "a.vtt#2", "chars 20-30", NULL, NULL, "metal case", 0.9) and
    ("o8", "r1", "ks", "a.vtt", "a.vtt#2", "chars 20-30", NULL, "plastic case", "metal case", 0.9);
  discrepancy (discrepancy_id, kind, claim_key, status VARCHAR) with the row ("x1", "value_conflict", "ka", "open")
And w has no .factpull/ledger directory
When main(["history", "plastic  CASE", "--workspace", w]) is called
Then it returns 0, stderr is empty, and stdout is exactly
  'decision "Plastic case"  2026-12-16  replaced by Metal case\n'
  '  open discrepancies: x1\n'
  '  colour: yellow\n'
  '    2026-12-09 10:00  blue  a.vtt [message a.vtt#1] "blue"  (earlier version)\n'
  '    2026-12-16 09:00  yellow  a.vtt [message a.vtt#2] "yellow"\n'
  '    undated  green  b.docx [message b.docx#4] "green"\n'
  '  decided_by -> "Jane"\n'
  '    2026-12-16 09:00  Jane  a.vtt [message a.vtt#2] "Jane"\n'

When main(["history", "--json", "--workspace", w, "Plastic case"]) is called (NAME after the options)
Then it returns 0 and json.loads(stdout)[0]["claims"][0]["timeline"] is
  [{"value": "blue", "source_id": "a.vtt", "message_id": "a.vtt#1", "location": "chars 0-4", "quote": "blue",
    "said": "2026-12-09T10:00:00Z", "current": False},
   {"value": "yellow", "source_id": "a.vtt", "message_id": "a.vtt#2", "location": "chars 0-6", "quote": "yellow",
    "said": "2026-12-16T09:00:00Z", "current": True},
   {"value": "green", "source_id": "b.docx", "message_id": "b.docx#4", "location": "chars 9-14", "quote": "green",
    "said": None, "current": True}]
And json.loads(stdout)[0] has the keys claim_key, entity_type, name, date, date_source, replaced_by,
  open_discrepancies and claims in that order, with claim_key "kd", name "Plastic case", date "2026-12-16",
  date_source "said", replaced_by ["Metal case"] and open_discrepancies ["x1"]
And stdout is exactly json.dumps(json.loads(stdout), ensure_ascii=False, indent=2) + "\n"

When main(["history", "Plastic case", "--type", "risk", "--workspace", w]) and
  main(["history", "Nobody", "--workspace", w]) are called
Then they return 1, print nothing to stdout, and print "factpull: no entity named Plastic case\n" and
  "factpull: no entity named Nobody\n" to stderr respectively

When main is called with each of ["history"], ["history", "a", "b"], ["history", "a", "--type"],
  each with "--workspace", w appended
Then each returns 3, prints nothing to stdout, and prints exactly
  "factpull: usage: factpull history NAME [--type TYPE] [--json] [--workspace DIR]\n" to stderr
```
