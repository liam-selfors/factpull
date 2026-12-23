# AC-ERASE-003

Covers: R-ERASE-002
Kind: generated-test

```gherkin
Given a workspace w with factpull.toml ([output] target "duckdb", duckdb_path "fp.duckdb", project_dir "model",
  history = true), the ledger of AC-ERASE-001, a current DuckDB file w/fp.duckdb holding the table entity (entity_key
  VARCHAR, entity_type VARCHAR, name VARCHAR) with rows ("e1", "person", "Zoë") and ("e2", "person", "Bo"), a model
  file w/model/models/factpull.yml giving entity the primary_key ["entity_key"] the way history-store's AC-HIST-002
  builds its model file, recorded into the real history with history-store's record, and a file
  w/model/target/run.json holding "Zoë"
When main(["erase", "--key", "entity", "person|zoë", "--yes", "--workspace", w]) is called
Then it returns 0; the history file's raw bytes contain no UTF-8 form of "Zoë" or "zoë" in NFC or NFD; no file
  w/fp.history.duckdb.tmp, w/fp.history.duckdb.wal or w/fp.history.duckdb.tmp.wal exists; the history's entity
  table holds versions of "person|bo" only
And stdout holds "other copies are searched with --name only" and ends "Run factpull build to rebuild the database
  without it."

When main(["erase", "--name", "Zoë", "--workspace", w]) is called
Then stdout holds "still in fp.duckdb: the database; factpull build rebuilds it" and "still in
  model/target/run.json: the dmt project; factpull build rewrites it"
```
