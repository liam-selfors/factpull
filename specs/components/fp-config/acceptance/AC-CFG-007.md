# AC-CFG-007

Covers: R-CFG-004
Kind: generated-test

```gherkin
Given a temporary directory w with w/factpull.toml and an empty directory w/a/b
When find_workspace(w/a/b) is called
Then it returns the absolute path of w

Given a temporary directory with no factpull.toml in it or any parent that the test controls,
  checked by first asserting no parent of it holds factpull.toml
When find_workspace(dir) is called
Then it raises ConfigError whose message starts "factpull.toml: " and contains "no workspace"
```
