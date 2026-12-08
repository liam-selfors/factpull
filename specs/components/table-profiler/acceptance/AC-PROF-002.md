# AC-PROF-002

Covers: R-PROF-002
Kind: generated-test

```gherkin
Given these value lists
When infer_type is called on each
Then it returns the type shown:
  [None, None] -> "string(16)"
  ["Yes", "no", None, "TRUE"] -> "boolean"
  ["1", "-20", "+3"] -> "integer"
  ["1", "3000000000"] -> "bigint"
  ["99999999999999999999"] -> "decimal(38,0)"
  ["12.5", "3", "-0.125"] -> "decimal(5,3)"
  ["2025-03-01", "2024-02-29"] -> "date"
  ["2025-02-30"] -> "string(16)"
  ["2025-03-01T09:30:00Z", "2025-03-01 10:00+02:00"] -> "timestamp_tz"
  ["2025-03-01T09:30"] -> "timestamp"
  ["2025-03-01T09:30Z", "2025-03-01T09:30"] -> "string(16)"
  ["x" * 65] -> "string(256)"
  ["x" * 5000] -> "string"
```
