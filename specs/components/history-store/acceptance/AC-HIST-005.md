# AC-HIST-005

Covers: R-HIST-005
Kind: generated-test

```gherkin
Given a temporary directory d, a DuckDB file d/"cur.duckdb" with, in schema main,
  conversation (conversation_id VARCHAR, started_at TIMESTAMPTZ) holding ("m1", 2026-12-01 09:00 UTC) and ("e1", NULL);
  message (message_id VARCHAR, conversation_id VARCHAR, sent_at TIMESTAMPTZ, start_seconds DECIMAL(12,3)) holding
  ("m1-1", "m1", NULL, 30), ("m1-2", "m1", NULL, 600), ("e1-1", "e1", 2026-11-20 08:00 UTC, NULL) and ("e1-2", "e1", NULL, NULL);
  observation (observation_id VARCHAR, claim_key VARCHAR, kind VARCHAR, entity_name VARCHAR, value VARCHAR,
  message_id VARCHAR) holding ("o1", "k1", "attribute", "LCD", "small", "m1-2"), ("o2", "k1", "attribute", "LCD",
  "small", "e1-1"), ("o3", "k1", "attribute", "LCD", "basic", "m1-1"), ("o4", "k2", "entity", "Ship  friday", NULL,
  "e1-2"), ("o5", "k2", "entity", "ship on friday", NULL, "m1-1");
  claim (claim_key VARCHAR, kind VARCHAR, current_value VARCHAR, claim_id VARCHAR) holding ("k1", "attribute", "small",
  "id1") and ("k2", "entity", NULL, "id2");
  claim_value (claim_key VARCHAR, value VARCHAR) holding ("k1", "small"), ("k1", "basic"), ("k2", "Ship friday") and
  ("k2", "ship on friday");
  a model listing all five tables (conversation, message and observation with their first column as primary key,
  claim ["claim_key"], claim_value ["claim_key", "value"])
When record is called with a BuildInfo whose built_at is 2026-12-02 10:00 UTC
Then claim_value's versions have: "id1|small" valid_from 2026-11-20 08:00 UTC (o2's sent_at, earlier than o1's
  2026-12-01 09:10 UTC) and valid_to 2026-12-01 09:00:30 UTC ("basic"'s valid_from); "id1|basic" valid_from
  2026-12-01 09:00:30 UTC and valid_to null; "id2|Ship friday" valid_from null (o4, whose entity_name normalizes to
  the same text, has no time) and valid_to null; "id2|ship on friday" valid_from 2026-12-01 09:00:30 UTC and
  valid_to null
And claim's versions have: "id1" valid_from 2026-11-20 08:00 UTC, "id2" valid_from 2026-12-01 09:00:30 UTC, both
  valid_to null
And conversation and message versions have valid_from and valid_to null, and there is no history table observation
And the history column claim_value.valid_from has the comment "When a source first stated this value; null when no source
  gave a time. Not when it held in the world."
```
