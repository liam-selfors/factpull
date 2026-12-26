# AC-DTASK-013

Covers: R-DTASK-006
Kind: generated-test

```gherkin
Given a workspace w whose DuckDB file (created by the test, schema main) has:
  extraction_run (run_id, source_id, pass_no BIGINT, started_at TIMESTAMPTZ) with rows ("r1", "b.eml", 1, 2026-12-20
    10:00:00+00) and ("r2", "b.eml", 2, 2026-12-20 10:00:00+00);
  observation (observation_id, run_id, claim_key, source_id, message_id, kind, entity_type, entity_name, attribute, value,
    stated_value, quote, claim_id VARCHAR), all of source "b.eml" and claim_key "K", in this order:
    ("o1", "r1", message "m2", "attribute", "contract", "Alder", "value", "1000", stated "10,000", "Alder is 10,000.", "c1"),
    ("o2", "r2", message "m2", "attribute", "project", "alder", "Value", "10000", stated NULL, "is 10,000", "c2"),
    ("o3", "r1", message "m9", "attribute", "contract", "Alder", "value", "10,000", stated NULL, "Still 10,000.", "c1"),
    ("o4", "r1", message "m2", "entity", "contract", "Alder", NULL, NULL, stated NULL, "Alder", "c4");
  claim (claim_key, group_id) with row ("K", "c1"); message (message_id, sender, sent_at VARCHAR) with row ("m2", "bo",
    "2026-01-07")
When S = statements(w) is called
Then S has two dicts. The first has target {"kind": "statement", "source_id": "b.eml", "message_id": "m2", "quote":
  "Alder is 10,000.", "stated_value": "10,000", "entity_name": "Alder", "attribute": "value", "entity_type": None},
  claim_key "K", claim "c1", entity_type "contract", sender "bo", sent_at "2026-01-07" and statement
  "s:" + the first 16 hex characters of the SHA-256 of
  'statement|["b.eml", "m2", "10000", "alder", "value", null]'
And the second is o3's, with message_id "m9", sender "-" and sent_at "-"
And statement_id(<the first target>) equals statement_id of that target with quote "other", entity_name "ALDER" and
  stated_value "10000", and differs from statement_id of it with entity_type "contract"
And same_value("1,000", "1000") and same_value(None, None) are True, same_value("1000", None) is False

When statements is called with a directory that holds no factpull.toml, inside an empty temporary directory
Then it raises TaskError whose code is 3
```
