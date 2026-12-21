# AC-LOAD-009

Covers: R-LOAD-005
Kind: generated-test

```gherkin
Given a DuckDB file in a temporary directory with table main.t (id INTEGER, v VARCHAR)
  and one batch for "t" with columns ["id", "v"], types ["integer", "string(16)"],
  rows [[str(i), "v" + str(i)] for i in 1..50000], and provenance a generator that yields
  ProvenanceRow(entity="t", entity_key=str(i), field="v", source_id="s.csv",
  location="row " + str(i) + ", column v", quote="v" + str(i), confidence=1.0) for i in 1..50000
  and counts how many times it is started
When load("duckdb", path, "", "main", [batch]) is called
Then it returns {"t": 50000, "factpull_provenance": 50000}, the generator was started once,
  and main.factpull_provenance holds 50000 rows, one of which has entity_key "777" and quote "v777"

Given the same table holding one row (9, 'keep') and a batch for "t" with columns ["id", "v"],
  types ["integer", "string(16)"], rows [["1", "a"]], and a provenance generator that
  yields one ProvenanceRow and then raises RuntimeError("stop")
When load("duckdb", path, "", "main", [batch]) is called
Then it raises LoadError whose message contains "stop", and main.t still holds exactly (9, 'keep')
```
