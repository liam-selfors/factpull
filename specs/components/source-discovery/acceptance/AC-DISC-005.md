# AC-DISC-005

Covers: R-DISC-004
Kind: generated-test

```gherkin
Given Sources a.csv (hash "1" * 64), b.csv (hash "2" * 64) and
  c.csv (hash "3" * 64), and a state file mapping "a.csv" to "1" * 64,
  "b.csv" to "9" * 64 and "old.csv" to "4" * 64
When compare(sources, state_path) is called
Then the result is ScanResult(new=["c.csv"], changed=["b.csv"],
  unchanged=["a.csv"], removed=["old.csv"])

Given the same Sources and a state_path that does not exist
When compare is called
Then new is ["a.csv", "b.csv", "c.csv"] and the other lists are empty
```
