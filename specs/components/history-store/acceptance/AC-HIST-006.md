# AC-HIST-006

Covers: R-HIST-002 R-HIST-006
Kind: generated-test

```gherkin
Given the fixture of AC-HIST-002 with one more table orders (order_id VARCHAR, customer_id VARCHAR) holding
  ("o1", "c1"), listed in the model after customers with primary_key ["order_id"] and foreign_keys
  [{"columns": ["customer_id"], "references": "ref('customers')", "referenced_columns": ["customer_id"]}]
When record is called with b
Then it succeeds and orders' version "o1" has customer_id "c1"

When orders' row becomes ("o1", "c9"), the SHA-256 of the history file is taken, and record is called with built_at
  2026-12-03 10:00 UTC
Then it raises HistoryCheckError with table "orders", key "o1", check "c" and the message "history check failed: orders
  key o1: refers to customers c9, which has no current version; the history was not changed"
And the history file's SHA-256 after closing every connection equals the one taken, and build_log still holds 1 row

Given a new temporary directory with the same failing current file and no history file
When record is called
Then it raises HistoryCheckError, and neither the history file nor its ".tmp" file exists afterwards

Given the fixture of AC-HIST-002 with the claim table holding two rows ("k1", ..., "id1") and ("k2", ..., "id1") (the
  same claim_id) and claim_value holding ("k1", "small", ...) and ("k2", "small", ...)
When record is called with b
Then it succeeds, claim's row keys are "id1|[\"k1\"]" and "id1|[\"k2\"]" and claim_value's are
  "id1|small|[\"k1\", \"small\"]" and "id1|small|[\"k2\", \"small\"]"
```
