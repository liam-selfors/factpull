# AC-CFG-009

Covers: R-CFG-002
Kind: generated-test

```gherkin
Given an empty factpull.toml
When load_config is called
Then config.output.history is True, and default_config_text() holds the line "history = true" after the line
  "postgres_url = \"\"" (each compared after removing any "#" comment and surrounding spaces)

Given a factpull.toml "[output]\nhistory = false"
When load_config is called
Then config.output.history is False

Given a factpull.toml "[output]\nhistory = \"no\""
When load_config is called
Then it raises ConfigError whose message starts "output.history: "

When the OutputConfig class is called with project_dir "/w/model", target "duckdb", duckdb_path "/w/f.duckdb" and
  postgres_url "" only, by keyword
Then its history is True
```
