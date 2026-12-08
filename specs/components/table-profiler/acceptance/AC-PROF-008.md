# AC-PROF-008

Covers: R-PROF-003
Kind: generated-test

```gherkin
Given name "2024 Sales!" with columns ["", "Amount"] and rows []
When profile_table is called
Then the profile's name is "c_2024_sales", row_count 0, primary_key [],
  column names ["column_1", "amount"], and each column has type "string(16)",
  nullable False, null_count 0, distinct_count 0, max_length 0 and unique False

Given name "***" with columns ["code"] and rows [["A"], ["B"]]
When profile_table is called
Then the profile's name is "table" and primary_key is ["code"]

Given name "items" with columns ["item_id", "id"] and rows [["1", None], ["2", "5"]]
When profile_table is called
Then primary_key is ["item_id"] (id has a None, so it is not a key candidate)
```
