# AC-PROF-011

Covers: R-PROF-005
Kind: generated-test

```gherkin
Given the name "x" * 63 and the name "x" * 64
When shorten_name is called on each
Then it returns "x" * 63, and "x" * 54 + "_" + the first 8 hex characters of sha256("x" * 64)

Given profile_table("t", "s.csv", ["cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc", "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"], [["1", "2"]])
When its column names are read
Then they are "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc" and "cccccccccccccccccccccccccccccccccccccccccccccccccccccc_71600a92"
```
