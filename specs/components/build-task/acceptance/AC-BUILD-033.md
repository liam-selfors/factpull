# AC-BUILD-033

Covers: R-BUILD-011
Kind: generated-test

```gherkin
Given a workspace w with [model] provider "none" whose sources folder holds forecast.csv ("contract_id,value\nALD-1,10000\n"),
  built once with the fake dmt (the DuckDB tables created by the test as in AC-BUILD-006)
Then the build's output has no "Corrections:" line and the model has no "correction" entity

Given w/.factpull/ledger/corrections.jsonl then holds one correction-ledger record: correction_id "x1", at
  "2026-12-26T10:00:00Z", action "corrected", actor "person:liam", note "per invoice", verb "source_wrong", value "1000",
  target {"kind": "cell", "source_id": "sources/forecast.csv", "table": "forecast", "row_key": "ALD-1",
  "column": "value", "stated_value": "10000"}
When main(["build", "--workspace", w]) is called with the fake dmt
Then it returns 0, stdout has the line "Corrections: 1 applied, 0 not applied, 0 disputed", the loaded forecast row
  ALD-1 has value "1000" with provenance location ending "; corrected x1 by person:liam at 2026-12-26T10:00:00Z", and
  the loaded correction table holds one row for x1 with status "applied"
When main(["build", "--force", "--workspace", w]) is called again
Then the same holds

Given a "withdrawn" record for x1 is then appended (at "2026-12-26T11:00:00Z")
When main(["build", "--force", "--workspace", w]) is called
Then forecast row ALD-1 has value "10000", the correction row for x1 has status "withdrawn", and stdout has
  "Corrections: 0 applied, 0 not applied, 0 disputed"

Given instead x1 in force and forecast.csv changed to "contract_id,value\nALD-1,1000\n"
When main(["build", "--workspace", w]) is called
Then the correction row has status "not_applied" and reason "source_now_agrees", and stdout has the line
  "  x1 sources/forecast.csv: source_now_agrees"
Given instead forecast.csv changed to "contract_id,value\nALD-1,12000\n"
Then the reason is "source_now_states 12000" and ALD-1 shows "12000"
```
