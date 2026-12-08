# AC-PROF-007

Covers: R-PROF-002
Kind: generated-test

```gherkin
Given these value lists, each at a rule's boundary
When infer_type is called on each
Then it returns the type shown:
  ["2147483647", "-2147483648"] -> "integer"
  ["2147483648"] -> "bigint"
  ["-2147483649"] -> "bigint"
  ["9223372036854775807"] -> "bigint"
  ["9223372036854775808"] -> "decimal(38,0)"
  [".5", "7."] -> "decimal(2,1)"
  ["1" * 30 + "." + "1" * 9] -> "float64"
  ["1" * 30 + "." + "1" * 8] -> "decimal(38,8)"
  ["1", "yes"] -> "string(16)"
  ["0", "1"] -> "integer"
  ["x" * 16] -> "string(16)"
  ["x" * 17] -> "string(64)"
  ["x" * 4096] -> "string(4096)"
  ["2025-03-01T09:30:15.250+05:30"] -> "timestamp_tz"
  ["2025-03-01 24:00"] -> "string(16)"
```
