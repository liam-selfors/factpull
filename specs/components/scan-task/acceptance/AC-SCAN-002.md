# AC-SCAN-002

Covers: R-SCAN-002
Kind: generated-test

```gherkin
Given a workspace w made with main(["init", w]), whose sources folder holds
  customers.csv, orders.json, app.log and memo.md, and whose .factpull/state.json maps
  "sources/app.log" to the SHA-256 of app.log's bytes, "sources/memo.md" to "0" * 64 and
  "sources/gone.csv" to "1" * 64
When main(["scan", "--workspace", w]) is called
Then it returns 0 and stdout's lines are exactly
  "unchanged log sources/app.log", "new table sources/customers.csv",
  "changed text sources/memo.md", "new tree sources/orders.json",
  "removed - sources/gone.csv" and "2 new, 1 changed, 1 unchanged, 1 removed"
```
