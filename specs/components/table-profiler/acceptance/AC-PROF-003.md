# AC-PROF-003

Covers: R-PROF-003
Kind: generated-test

```gherkin
Given name "Customers", source_id "sources/Customers.csv", columns
  ["Customer ID", "Name", "Email", "name"] and rows
  [["1", "Ada", "ada@x.io", "a"], ["2", "Bob", None, "b"], ["3", "Ada", "c@x.io", "c"]]
When profile_table is called
Then the profile's name is "customers", row_count 3, primary_key ["customer_id"],
  column names ["customer_id", "name", "email", "name_2"],
  and the "email" column has type "string(16)", nullable true, null_count 1,
  distinct_count 2, max_length 8, unique false,
  and the "name" column has distinct_count 2 and unique false,
  and the "customer_id" column has source_name "Customer ID", type "integer" and unique true
```
