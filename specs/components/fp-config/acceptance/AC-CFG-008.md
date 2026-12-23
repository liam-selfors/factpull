# AC-CFG-008

Covers: R-CFG-005
Kind: generated-test

```gherkin
Given two temporary directories, a with factpull.toml holding default_config_text() and b with an empty factpull.toml
When load_config(a) and load_config(b) are called
Then the two Configs have equal connections, model, extract, sources.exclude,
  output.target, output.postgres_url and output.history, and the line just before the line
  "[extract]" in default_config_text() starts with "#"
```
