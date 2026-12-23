# AC-BUILD-023

Covers: R-BUILD-002
Kind: generated-test

```gherkin
Given a workspace w made with factpull.toml defaults and [model] provider "none", the fake dmt,
  a template with main.items (id INTEGER, qty INTEGER), one source items.csv ("id,qty\n1,5\n") (no party
  column, so no party is found),
  and the real table-ingest module, loaded as the dependency-loading rule states and kept in
  sys.modules, whose read_tables and table_batches are wrapped (monkeypatch) to record each call
  and then call the original
When main(["build", "--workspace", w]) is called
Then it returns 0, read_tables was called once with one source whose source_id is
  "sources/items.csv", and table_batches was called once
```
