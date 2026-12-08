# AC-LOAD-004

Covers: R-LOAD-001
Kind: generated-test

```gherkin
Given these (text, type) pairs
When convert is called on each
Then it returns:
  ("No", "boolean") -> False
  ("FALSE", "boolean") -> False
  ("true", "boolean") -> True
  ("7", "smallint") -> 7
  ("7", "integer") -> 7
  ("2.5", "float64") -> 2.5
  ("2.5", "float32") -> 2.5
  ("12", "decimal(38,0)") -> Decimal("12")
  ("2025-03-01T09:30:00", "timestamp") -> datetime(2025, 3, 1, 9, 30)
  ("2025-03-01 09:30:00+02:00", "timestamp_tz") -> datetime(2025, 3, 1, 9, 30, tzinfo=timezone(timedelta(hours=2)))
  ('{"a": 1}', "json") -> '{"a": 1}'
  ("x", "string") -> "x"

Given each of ("maybe", "boolean"), ("2025-13-01", "date"), ("1.5", "integer"), ("abc", "decimal(5,2)")
When convert is called
Then it raises LoadError whose message contains the text and the type
```
