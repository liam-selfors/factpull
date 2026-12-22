# AC-BUILD-012

Covers: R-BUILD-002
Kind: generated-test

```gherkin
Given a workspace whose only source is desk.log
  ("2001-03-30 09:14:02,250 INFO deal D-101 approved\n2001-03-30 09:14:03 ERROR pricing failed\n  at quote()\n"),
  a fake dmt, and a DuckDB file in which the test has created main.desk
  (desk_key BIGINT, log_line INTEGER, time TIMESTAMP, time_text VARCHAR, level VARCHAR, message VARCHAR)
When main(["build", "--workspace", w]) is called
Then it returns 0, stdout's first line is
  "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds",
  main.desk holds exactly 2 rows, the first with time 2001-03-30 09:14:02.250 and time_text
  '2001-03-30 09:14:02,250', the second with log_line 2, level 'ERROR' and message
  'pricing failed\n  at quote()', and main.factpull_provenance has a row with entity "desk",
  entity_key "2", field "message", source_id "sources/desk.log",
  location "line 2, field message", quote "pricing failed\n  at quote()" and confidence 1.0,
  and a row with entity_key "1", field "time_text", location "line 1, field time_text" and
  quote "2001-03-30 09:14:02,250"
```
