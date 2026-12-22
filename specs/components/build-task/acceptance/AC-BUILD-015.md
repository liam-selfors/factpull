# AC-BUILD-015

Covers: R-BUILD-004
Kind: generated-test

```gherkin
Given a workspace whose [model] provider is "none", whose [output] target is "postgres" with a
  postgres_url on 127.0.0.1 and a port nothing listens on, with a user and no password
  ("postgresql://factpull@127.0.0.1:<port>/factpull"), and whose only source is t.csv ("id\n1\n")
  And a fake dmt that, when its first argument is "plan", writes the JSON text of the file
  <tmp_path>/plan.json, when that file exists, to target/plan.json in its working directory
  And a step is {"kind": <kind>, "relation_key": "public.t", "reasons": [{"detail": <detail>}]}
When main(["build", "--workspace", w, "--force"]) is called with no <tmp_path>/plan.json, and then once for each plan
  {"steps": [step]} with (kind, detail) of ("create_table", {}), ("drop_table", {}), ("drop_column", {}),
  ("alter_column_comment", {}), ("add_column", {"requires_empty_table": false}),
  ("alter_column_type", {"change": "widening"}) and ("alter_column_nullable", {"nullable": true})
Then each time it returns 1, the fake dmt's log for that call is compile, plan, apply, stdout has no
  "Emptied", and stderr contains "factpull: load failed: " and not "the tables are empty"

When it is called once for each plan with (kind, detail) of ("add_column", {"requires_empty_table": true}),
  ("alter_column_type", {"change": "incompatible"}), ("alter_column_type", {"change": "narrowing"}),
  ("alter_column_nullable", {"nullable": false}), ("add_constraint", {}) and ("rebuild_table", {}),
  each time after <w>/.factpull/build.json was written by the test
Then each time it returns 1, the log for that call is compile, plan (apply is not run, because the
  tables could not be emptied), stderr contains "factpull: load failed: " and not
  "the tables are empty", and <w>/.factpull/build.json does not exist
```
