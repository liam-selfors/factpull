# AC-BUILD-019

Covers: R-BUILD-007
Kind: generated-test

```gherkin
Given the workspace, fake dmt and stubs of AC-BUILD-018, with postgres_url
  "postgresql://factpull@127.0.0.1:<a port nothing listens on>/factpull" (no password), t.csv "id,name,city\n1,a,Oslo\n",
  and <w>/.factpull/build.json written by the test before each build
When main(["build", "--workspace", w, "--force"]) runs once with each refused.json of:
  {"refusals": [(notes, x)]}, a table not in the model; {"refusals": [(t, city)]} with "code" "E999";
  {"refusals": [(t, city)]} with "relation_key" "other.t"; {"refusals": []}; and {"steps": []}
Then each returns 1, empty_tables and load were not called, the dmt log is compile, plan, stdout has
  no "Emptied", and stderr contains "factpull: dmt plan failed (exit 2)" and not "the tables are empty"

When refused.json is {"refusals": [(t, city)]} and the fake dmt exits 1 instead of 2 on that plan
Then it returns 1 and empty_tables was not called

When the fake dmt keeps refused.json, so it refuses every plan
Then it returns 1, the dmt log is compile, plan, plan, empty_tables was called once, the last line of
  stderr is "factpull: the tables are empty until the next successful build", and build.json does not exist

When empty_tables raises LoadError("boom")
Then it returns 1, the dmt log is compile, plan, stderr contains "factpull: load failed: boom", and
  build.json does not exist

When the target is "duckdb"
Then it returns 1, the dmt log is compile, plan, and empty_tables was not called
```
