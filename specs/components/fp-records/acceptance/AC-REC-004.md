# AC-REC-004

Covers: R-REC-003
Kind: generated-test

```gherkin
Given three Facts and a path "out/facts.jsonl" under a temporary
  directory where "out" does not exist
When write_facts(facts, path) and then read_facts(path) are called
Then the file has exactly 3 non-blank lines and read_facts returns the
  three facts in the same order
```
