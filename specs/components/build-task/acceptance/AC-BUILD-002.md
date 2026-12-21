# AC-BUILD-002

Covers: R-BUILD-002
Kind: generated-test

```gherkin
Given a workspace whose only source is events.csv ("what,who\nopen,Ada\nclose,\n"), a fake dmt,
  and a DuckDB file in which the test has created main.events (events_key BIGINT, what VARCHAR, who VARCHAR)
When main(["build", "--workspace", w]) is called
Then it returns 0, main.events holds exactly (1, 'open', 'Ada') and (2, 'close', NULL),
  and main.factpull_provenance holds exactly 3 rows, one of which has entity "events",
  entity_key "1", field "who", source_id "sources/events.csv", location "line 2, column who",
  quote "Ada" and confidence 1.0
```
