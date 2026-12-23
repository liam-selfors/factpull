# AC-HIST-004

Covers: R-HIST-004
Kind: generated-test

```gherkin
Given the fixture of AC-HIST-002 recorded once with b (build 1)
When customers is recreated in the current file as (customer_id VARCHAR, name VARCHAR, city BIGINT, tier VARCHAR) holding
  ("c1", "Ada", 7, "gold") and ("c2", "Bo", NULL, NULL), the model's customers entry gets those columns, pairs is dropped
  from the current file and the model, and record is called with built_at 2026-12-03 10:00 UTC
Then the history table customers has columns city of type VARCHAR and tier of type VARCHAR, still holds build 1's
  versions with city "Oslo" and "Rome", and c1's new version has city "7" and tier "gold"
And schema_log's build 2 rows are exactly ("customers", "tier", "added", NULL, "VARCHAR") and
  ("pairs", NULL, "table_removed", NULL, NULL) (city's history column was VARCHAR already, the wider type of VARCHAR and
  BIGINT, so nothing was widened)
And pairs holds a tombstone for "[\"x\", \"1\"]" with build_id 2, and table_state's pairs row has removed true
And customers_as_of(TIMESTAMPTZ '2026-12-04 00:00+00') has the column tier

Given instead the fixture with customers (customer_id VARCHAR, name VARCHAR, n INTEGER) holding ("c1", "Ada", 1),
  recorded once
When n becomes BIGINT holding 5000000000 and record is called again
Then schema_log holds ("customers", "n", "widened", "INTEGER", "BIGINT") and the history column n has type BIGINT

When the model's customers primary_key becomes ["name"] and record is called again
Then schema_log holds a row ("customers", NULL, "key_changed", "[\"customer_id\"]", "[\"name\"]"), customers holds a
  tombstone for "c1" and a version for "Ada"

When the history file's customers columns are listed after all of these
Then no column was dropped or renamed, and every version recorded earlier is still there unchanged
```
