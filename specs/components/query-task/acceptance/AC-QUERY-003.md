# AC-QUERY-003

Covers: R-QUERY-002
Kind: generated-test

```gherkin
Given the values None, True, 3.0, 2.5, Decimal("12.50"), date(2025, 3, 1),
  datetime(2025, 3, 1, 9, 30), "a\tb\nc" and 7
When format_value is called on each
Then it returns "", "true", "3", "2.5", "12.50", "2025-03-01", "2025-03-01T09:30:00", "a b c" and "7"
```
