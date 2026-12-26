# AC-TING-009

Covers: R-TING-004
Kind: generated-test

```gherkin
Given a source "forecast.csv" holding "contract_id,value\nALD-1,10000\nBRK-2,500\n", read with read_tables, whose profile
  has primary_key "contract_id", and its entity type from table-modeler
And corrections [C] where C is a correction-ledger record in force: correction_id "x1", actor "person:liam", at
  "2026-12-26T10:00:00Z", verb "source_wrong", value "1000", target {"kind": "cell", "source_id": "forecast.csv",
  "table": <the entity's name>, "row_key": "ALD-1", "column": "value", "stated_value": "10000"}
When table_batches(entity_types, tables, corrections=[C], outcomes=O) is called with O an empty list
Then the batch's row for ALD-1 has value "1000" and BRK-2's is unchanged, and the TableSet's rows still hold "10000"
And the provenance row for ALD-1's value has quote "10000" and location "line 2, column value; corrected x1 by
  person:liam at 2026-12-26T10:00:00Z"
And O is [{"correction_id": "x1", "status": "applied", "reason": None}]

Given instead the file holds "contract_id,value\nALD-1,1000\n"
Then O is [{"correction_id": "x1", "status": "not_applied", "reason": "source_now_agrees"}]
Given instead "contract_id,value\nALD-1,12000\n"
Then O's reason is "source_now_states 12000" and the cell shows "12000"
Given instead "contract_id,value\nBRK-2,500\n"
Then O's reason is "statement_gone" and no row changes

Given the first file and corrections [C, D], D the same target with correction_id "x2", actor "person:bo", value "1200"
Then the cell shows "10000" and O is [{"correction_id": "x1", "status": "disputed", "reason": None},
  {"correction_id": "x2", "status": "disputed", "reason": None}]
```
