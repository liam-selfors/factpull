# AC-PROF-010

Covers: R-PROF-001
Kind: generated-test

```gherkin
Given the input ("A" * 70, 1)
When normalize_name is called
Then it returns "a" * 54 + "_6bd5e503", which is 63 characters long

Given the input ("b" * 63, 1)
When normalize_name is called
Then it returns "b" * 63 unchanged
```
