# AC-PROF-004

Covers: R-PROF-003
Kind: generated-test

```gherkin
Given name "orders" with columns ["id", "order_id"] and rows [["1", "10"], ["2", "11"]]
When profile_table is called
Then primary_key is ["id"]

Given name "orders" with columns ["ref", "order_id"] and rows [["a", "10"], ["b", "11"]]
When profile_table is called
Then primary_key is ["order_id"]

Given name "events" with columns ["what", "when"] and rows [["a", "1"], ["a", "1"]]
When profile_table is called
Then primary_key is []
```
