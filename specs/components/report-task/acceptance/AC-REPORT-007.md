# AC-REPORT-007

Covers: R-REPORT-002
Kind: generated-test

```gherkin
Given a workspace w whose factpull.toml sets output.duckdb_path to a DuckDB file in which the test created, in schema main
  (all columns VARCHAR except started_at, first_seen TIMESTAMPTZ, support BIGINT, confidence DECIMAL(4,3)):
  extraction_run (run_id, source_id, content_hash, model_name, prompt_version, started_at):
    ("r1", "a.vtt", "h1", "m", "p", 2026-12-18 10:00+00);
  claim (claim_key, kind, entity_type, entity_name, subject, target_name, current_value, support, first_seen):
    ("kd", "entity", "decision", "Use nohup or tmux", NULL, NULL, "true", 1, 2026-12-18 10:00+00);
  claim_value (claim_key, value, first_seen): ("kd", "use nohup  or tmux", 2026-12-18 10:00+00),
    ("kd", "use tmux", 2026-12-18 11:00+00), ("kd", "run it in screen", 2026-12-18 10:30+00);
  observation (observation_id, run_id, claim_key, source_id, message_id, location, quote, confidence):
    ("o1", "r1", "kd", "a.vtt", NULL, "chars 0-9", "use nohup", 0.9);
  discrepancy (discrepancy_id, claim_key, status) with no rows, and an empty .factpull/ledger folder
When main(["report", "--since", "2026-12-18", "--until", "2026-12-18", "--workspace", w]) is called
Then stdout's decision lines are exactly '- 2026-12-18 (first read)  Use nohup or tmux\n    "use nohup" a.vtt [chars 0-9]\n'
  '    also worded as: "run it in screen", "use tmux"\n'

When main(["report", "--json", "--since", "2026-12-18", "--until", "2026-12-18", "--workspace", w]) is called
Then the decision's also_worded_as is ["run it in screen", "use tmux"], its last key

When the claim_value table is dropped and the text report is run again
Then its decision lines have no "also worded as" line
```
