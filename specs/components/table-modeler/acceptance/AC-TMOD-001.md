# AC-TMOD-001

Covers: R-TMOD-001
Kind: generated-test

```gherkin
Given a profile from table-profiler's profile_table("customers", "sources/customers.csv",
  ["Customer ID", "Email"], [["1", "a@x.io"], ["2", None]])
When build_model([profile], []) is called
Then the model has one entity type named "customers" with description
  "Rows of sources/customers.csv.", source_ids ["sources/customers.csv"],
  primary_key ["customer_id"], and fields
  customer_id (type "integer", nullable False, description 'From column "Customer ID".')
  and email (type "string(16)", nullable True), and relationships []
```
