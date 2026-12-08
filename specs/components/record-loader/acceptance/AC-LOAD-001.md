# AC-LOAD-001

Covers: R-LOAD-001
Kind: generated-test

```gherkin
Given these (text, type) pairs
When convert is called on each
Then it returns:
  (None, "integer") -> None
  ("Yes", "boolean") -> True
  ("-12", "bigint") -> -12
  ("12.50", "decimal(5,2)") -> Decimal("12.50")
  ("2025-03-01", "date") -> date(2025, 3, 1)
  ("2025-03-01 09:30Z", "timestamp_tz") -> datetime(2025, 3, 1, 9, 30, tzinfo=timezone.utc)
  ("a@x.io", "string(16)") -> "a@x.io"

Given ("twelve", "integer")
When convert is called
Then it raises LoadError whose message contains "twelve" and "integer"
```
