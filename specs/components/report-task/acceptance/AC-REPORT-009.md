# AC-REPORT-009

Covers: R-REPORT-004
Kind: generated-test

```gherkin
Given a workspace w whose factpull.toml sets output.duckdb_path to a DuckDB file in which the test created, in schema main
  (all columns VARCHAR except started_at, sent_at, first_seen TIMESTAMPTZ, support BIGINT, confidence DECIMAL(4,3)):
  extraction_run (run_id, kind, source_id, content_hash, model_name, prompt_version, started_at):
    ("r1", "extraction", "a.vtt", "h1", "m", "p1", 2026-12-18 10:00+00) and, the run of a fact a person added later,
    ("correction:x9", "correction", "a.vtt", "h1", "correction", "correction", 2026-12-27 10:00+00);
  message (message_id, conversation_id, sent_at): ("a.vtt#2", "c1", 2026-12-16 09:00+00);
  conversation (conversation_id, started_at): ("c1", 2026-12-09 09:00+00);
  claim (claim_key, kind, entity_type, entity_name, subject, target_name, current_value, support, first_seen):
    ("kd", "entity", "decision", "Plastic case", NULL, NULL, "true", 1, 2026-12-18 10:00+00) and
    ("ka", "attribute", "decision", "Plastic case", "colour", NULL, "red", 2, 2026-12-18 10:00+00);
  observation (observation_id, run_id, claim_key, source_id, message_id, location, value, target_name, quote, confidence):
    ("o6", "r1", "kd", "a.vtt", "a.vtt#2", "chars 0-12", NULL, NULL, "plastic case", 0.9),
    ("o2", "r1", "ka", "a.vtt", "a.vtt#2", "chars 0-6", "yellow", NULL, "yellow", 0.9) and
    ("correction:x9", "correction:x9", "ka", "a.vtt", "a.vtt#2", "entered by person:liam", "red", NULL, "Paint it red.", 1.0);
  discrepancy (discrepancy_id, kind, claim_key, status) with no rows
And w has no .factpull/ledger directory
When main(["history", "plastic case", "--workspace", w]) is called
Then it returns 0, stderr is empty, and stdout has the line '    2026-12-16 09:00  yellow  a.vtt [message a.vtt#2] "yellow"'
  (r1 is still current, though the added fact's run is later) and a line that contains
  '  red  a.vtt [message a.vtt#2] "Paint it red."', and no line of stdout ends with "(earlier version)"
Given instead the extraction_run table without its kind column and without the correction:x9 row, and no
  correction:x9 observation
Then the same call's stdout has the yellow line and no line containing '"Paint it red."'
Given instead observation also has columns stated_value and correction_id VARCHAR, o2's being "$84,000" and "x1"
  (a correction changed o2's value) and the correction:x9 row's NULL
When the same call is made
Then stdout has the line '    2026-12-16 09:00  yellow (corrected; stated $84,000)  a.vtt [message a.vtt#2] "yellow"'
And main(["history", "plastic case", "--json", "--workspace", w]) gives o2's timeline entry "stated": "$84,000" and the
  other entries "stated": None
Given instead the database of the first case, with observation given a column entered_by VARCHAR, "person:liam" for
  the correction:x9 row and NULL for the others
Then the first call's stdout has a line that contains '  red (entered by person:liam)  a.vtt [message a.vtt#2] "Paint it red."'
  and the yellow line as before
```
