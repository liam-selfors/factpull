# AC-TMOD-001

Covers: R-TMOD-001
Kind: generated-test

```gherkin
Given a profile from table-profiler's profile_table("customers", "sources/customers.csv",
  ["Customer ID", "Email"], [["1", "a@x.io"], ["2", None]])
When build_model([profile], []) is called
Then the model has one entity type named "customers" with description
  "Rows of customers.csv.", source_ids ["sources/customers.csv"],
  primary_key ["customer_id"], and fields
  customer_id (type "integer", nullable False, description 'From column "Customer ID".')
  and email (type "string(16)", nullable True), and relationships []

Given profiles from profile_table("ext", "/Users/me/work/outside/ext.csv", ["id"], [["1"]])
  and profile_table("old", "C:\\data\\old.csv", ["id"], [["1"]])
When build_model(those profiles, []) is called
Then entity type "ext" has description "Rows of ext.csv." and source_ids ["/Users/me/work/outside/ext.csv"],
  and entity type "old" has description "Rows of old.csv."
```
