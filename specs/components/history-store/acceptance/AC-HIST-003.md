# AC-HIST-003

Covers: R-HIST-003 R-HIST-005
Kind: generated-test

```gherkin
Given the fixture of AC-HIST-002 recorded once with b (build 1, at 2026-12-02 10:00 UTC)
When the current file is changed (customers: c1's city "Bergen", c2 deleted, ("c3", "Cy", "Oslo") added; lines replaced by
  (1, "A", 2) and (2, "B", 1); entity replaced by (1, "person", "Ada", NULL), (2, "decision", "Ship Friday", NULL) and
  (3, "decision", "Hire", NULL); decision replaced by (2, "Ship Friday", "Ada") and (3, "Hire", NULL))
  and record is called with b changed to built_at 2026-12-03 10:00 UTC, table_sources_changed True,
  other_sources_changed False
Then it returns build_id 2, versions 4, deleted 2, tables ["customers", "decision", "entity", "lines"], causes ["source"]
And customers has a version c1 with city "Bergen" and cause "source", a version c3, and a tombstone c2 (deleted true,
  name and city null); lines has one new row: a tombstone for md5("A|2") + "#2"; entity's new version is
  "decision|hire" only; decision's new version is "decision|hire" only, with owner null

When the claim row's current_value becomes "very small" and claim_value gets the row ("k1", "very small", 1, T2, T2)
  with T2 = 2026-12-04 09:00 UTC, the current file gets the table audit_event (event_id VARCHAR) holding ("e1"), and
  record is called with built_at 2026-12-04 10:00 UTC and both source flags False
Then it returns build_id 3, versions 2, deleted 0, tables ["claim", "claim_value"], causes ["correction"], and claim's
  new version id1 has cause "correction" and current_value "very small", and claim_value's new version is
  "id1|very small"

When, on a connection to the history file, these queries run
Then select city from customers_as_of(TIMESTAMPTZ '2026-12-02 12:00+00') where row_key = 'c1' returns "Oslo";
  select row_key from customers_as_of(TIMESTAMPTZ '2026-12-03 12:00+00') order by 1 returns c1, c3;
  select row_key, deleted from customers_changes(TIMESTAMPTZ '2026-12-02 12:00+00', TIMESTAMPTZ '2026-12-03 12:00+00')
  order by 1 returns (c1, false), (c2, true), (c3, false);
  and in customers_periods, c1's first version has recorded_to 2026-12-03 10:00 UTC

When the current file gets the table extraction_run (run_id VARCHAR) holding ("r1") and ("r2"), and record is called
  again with built_at 2026-12-05 10:00 UTC, factpull "0.1.0a7", config_sha256 "c2" and both source flags False
Then it returns causes ["model", "config", "upgrade"], versions 0 and deleted 0
```
