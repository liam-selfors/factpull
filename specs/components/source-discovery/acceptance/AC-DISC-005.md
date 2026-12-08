# AC-DISC-005

Covers: R-DISC-004
Kind: generated-test

```gherkin
Given Sources a.csv (hash "11...1", 64 characters), b.csv (hash "22...2") and
  c.csv (hash "33...3"), and a state file mapping "a.csv" to "11...1",
  "b.csv" to "99...9" and "old.csv" to "44...4"
When compare(sources, state_path) is called
Then the result is ScanResult(new=["c.csv"], changed=["b.csv"],
  unchanged=["a.csv"], removed=["old.csv"])

Given the same Sources and a state_path that does not exist
When compare is called
Then new is ["a.csv", "b.csv", "c.csv"] and the other lists are empty
```
