# AC-REPORT-008

Covers: R-REPORT-005
Kind: generated-test

```gherkin
Given a workspace w whose factpull.toml sets output.duckdb_path to a DuckDB file in which the test created, in schema main
  (all columns VARCHAR except started_at, sent_at, first_seen TIMESTAMPTZ, support BIGINT, confidence DECIMAL(4,3)):
  extraction_run (run_id, source_id, content_hash, model_name, prompt_version, started_at):
    ("r1", "a.mbox", "h1", "m", "p", 2026-12-18 10:00+00);
  message (message_id, conversation_id, sent_at): ("m1", "c1", 2026-12-16 09:00+00), ("m2", "c1", 2026-12-17 09:00+00);
  conversation (conversation_id, started_at): ("c1", 2026-12-16 09:00+00);
  claim (claim_key, kind, entity_type, entity_name, subject, target_name, current_value, support, first_seen), in this order,
    each with first_seen 2026-12-18 10:00+00:
    ("kc", "attribute", "project", "Project Alpha", "cost", NULL, "2000", 1),
    ("kda", "attribute", "decision", "Ship Friday", "day", NULL, "friday", 1),
    ("kai", "relationship", "action_item", "Send quote", "owned_by", "Ada", "true", 1),
    ("kad", "attribute", "action_item", "Send quote", "due_date", NULL, "2026-12-30", 1);
  observation (observation_id, run_id, claim_key, source_id, message_id, location, value, target_name, quote, confidence):
    ("o1", "r1", "kc", "a.mbox", "m2", "chars 0-9", "2000", NULL, "costs 2000", 0.9),
    ("o2", "r1", "kda", "a.mbox", "m1", "chars 0-11", "friday", NULL, "ship Friday", 0.9),
    ("o3", "r1", "kai", "a.mbox", "m1", "chars 12-20", NULL, "Ada", "Ada sends", 0.9),
    ("o4", "r1", "kad", "a.mbox", "m2", "chars 21-30", "2026-12-30", NULL, "by the 30th", 0.9);
  discrepancy (discrepancy_id, kind, claim_key, status): none
And w has no .factpull/ledger directory
When main(["history", "--json", "--workspace", w, "project alpha"]) is called
Then it returns 0 and json.loads(stdout) holds one entity, with claim_key "entity|project|project alpha", entity_type
  "project", name "Project Alpha", date "2026-12-17", date_source "said", replaced_by [], open_discrepancies [], and
  claims holding one claim, with claim_key "kc" and current_value "2000"

When main(["report", "--json", "--since", "2026-12-15", "--workspace", w], now="2026-12-21T12:00:00Z") is called
Then json.loads(stdout)["decisions"] holds one decision, named "Ship Friday", with date "2026-12-16" and attributes
  [{"name": "day", "value": "friday"}]
And json.loads(stdout)["action_items"] holds one item, named "Send quote", with owner "Ada" and due "2026-12-30"

When main(["history", "--workspace", w, "Project Alfa"]) is called
Then it returns 1 and stderr is "factpull: no entity named Project Alfa; closest: Project Alpha\n"

When main(["history", "--workspace", w, "zzz"]) is called
Then it returns 1 and stderr is "factpull: no entity named zzz\n"
```
