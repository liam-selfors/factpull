# AC-TMOD-004

Covers: R-TMOD-001
Kind: generated-test

```gherkin
Given two TableProfiles built directly with table-profiler's dataclasses, in this order:
  "zeta" (source_id "z.csv", primary_key ["id"], columns: id integer with nullable True
  and source_name "ID", note string(64) nullable False source_name "Note") and
  "alpha" (source_id "a.csv", primary_key ["code"], columns: code string(16) nullable False source_name "Code")
When build_model(profiles, []) is called
Then entity_types are named ["zeta", "alpha"] in that order,
  zeta's field "id" has nullable False (a primary key column is never nullable) and description 'From column "ID".',
  zeta's field "note" has type "string(64)", nullable False and accepted_values None,
  alpha's primary_key is ["code"] and its source_ids are ["a.csv"],
  and no entity has a field whose name ends in "_key"
```
