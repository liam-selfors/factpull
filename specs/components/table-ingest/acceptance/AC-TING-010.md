# AC-TING-010

Covers: R-TING-004
Kind: generated-test

```gherkin
Given a source "forecast.csv" holding "contract_id,value,owner\nALD-1,10000,Bo\nBRK-2,500,Cy\n", read with read_tables,
  whose profile has primary_key "contract_id", and its entity type from table-modeler, whose fields have types
  string(16), integer and string(16)
And cell corrections, each a dict {"correction_id", "at": "2026-12-26T10:00:00Z", "action": "corrected", "actor":
  "person:ann", "note": "n", "verb": "source_wrong", "target", "value"} whose target is {"kind": "cell", "source_id":
  "forecast.csv", "table": <the entity's name>, "row_key", "column", "stated_value"}, given as
  (correction_id, row_key, column, stated_value, value)
When table_batches(entity_types, tables, corrections=[("k1", "ALD-1", "contract_id", "ALD-1", "BRK-2"),
  ("k2", "ALD-1", "value", "10000", "to be agreed"), ("k3", "BRK-2", "owner", "Cy", "Jane Smith"),
  ("k4", "ALD-1", "owner", "Bo", "Alexandra Montgomery"), ("k5", "BRK-2", "value", "500", "1,000")], outcomes=O) is
  called with O an empty list
Then O is [{"correction_id": "k1", "status": "not_applied", "reason": "key_column"},
  {"correction_id": "k2", "status": "not_applied", "reason": "does not fit integer"},
  {"correction_id": "k3", "status": "applied", "reason": None},
  {"correction_id": "k4", "status": "not_applied", "reason": "does not fit string(16)"},
  {"correction_id": "k5", "status": "applied", "reason": None}]
And the batch's rows are [["ALD-1", "10000", "Bo"], ["BRK-2", "1000", "Jane Smith"]]

When it is called with two corrections of ALD-1's value, both with stated_value "10000", with values "1000" and "1200"
Then both outcomes are "disputed" and the row holds "10000"
When it is called with two corrections of BRK-2's owner, with stated_value "Cy" and values "Jane Smith" and "jane  smith"
Then neither outcome is "disputed" (their values are equal)
When it is called with one correction of ALD-1's value, with stated_value "10000" and value "3000000000"
Then its outcome's reason is "does not fit integer"
```
