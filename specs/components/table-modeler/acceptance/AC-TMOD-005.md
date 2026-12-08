# AC-TMOD-005

Covers: R-TMOD-002
Kind: generated-test

```gherkin
Given a TableProfile built directly: name "log", source_id "log.csv", primary_key [],
  columns "log_key" (string(16), nullable True) and "log_key_2" (integer, nullable True)
When build_model([profile], []) is called
Then the entity "log" has fields named ["log_key_3", "log_key", "log_key_2"],
  its primary_key is ["log_key_3"], and the field "log_key_3" has type "bigint",
  nullable False, description "Row number in the source, from 1." and accepted_values None

Given a TableProfile "plain" with primary_key [] and one column "value"
When build_model([profile], []) is called
Then its fields are named ["plain_key", "value"] and its primary_key is ["plain_key"]
```
