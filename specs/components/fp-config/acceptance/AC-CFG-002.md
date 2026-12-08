# AC-CFG-002

Covers: R-CFG-001
Kind: generated-test

```gherkin
Given a temporary directory with no factpull.toml
When load_config(dir) is called
Then it raises ConfigError whose message starts "factpull.toml: " and contains "not found"

Given a factpull.toml containing "[sources" (unterminated)
When load_config(dir) is called
Then it raises ConfigError whose message starts "factpull.toml: " and contains "invalid TOML"
```
