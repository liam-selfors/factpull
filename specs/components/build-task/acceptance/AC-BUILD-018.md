# AC-BUILD-018

Covers: R-BUILD-007
Kind: generated-test

```gherkin
Given a workspace w with provider "none" and target "postgres" with postgres_url
  "postgresql://factpull@127.0.0.1:<a port nothing listens on>/factpull", a fake dmt that refuses once,
  and empty_tables and load replaced, empty_tables returning sorted(changed)
  And a refusal (<table>, <column>) is {"code": "E501", "relation_key": "public.<table>", "column": <column>}
When, for each shape, the sources folder holds only its files, the test has written <w>/.factpull/build.json,
  refused.json is {"refusals": [<its refusals>]}, and main(["build", "--workspace", w, "--force"]) runs:
  | new column, no blanks | t.csv "id,name,city\n1,a,Oslo\n"                    | (t, city), (t, name) |
  | generated key needed  | t.csv "id,name\n1,a\n1,b\n"                         | (t, t_key)           |
  | renamed column        | t.csv "id,w\n1,abc\n"                               | (t, w)               |
  | new relationship      | orders.csv "order_id,customer_id\n10,1\n" and customers.csv "customer_id,name\n1,a\n" | (orders, customer_id) |
Then each returns 0, the dmt log is compile, plan, plan, apply, test, empty_tables was called once with
  "public", `changed` exactly [<the refused table>] and `tables` holding it, then load once, stdout has
  "Emptied 1 table(s) to apply the new model: <table>" before "Build complete", and build.json exists

When empty_tables returns [] for the first shape
Then it returns 0 and stdout has no "Emptied"
```
