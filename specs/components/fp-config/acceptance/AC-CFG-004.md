# AC-CFG-004

Covers: R-CFG-002
Kind: generated-test

```gherkin
Given a factpull.toml "[sources]\npath = [\"x\"]"
When load_config is called
Then it raises ConfigError whose message is "sources.path: unknown key"

Given a factpull.toml "[outputs]\ntarget = \"duckdb\""
When load_config is called
Then it raises ConfigError whose message starts "outputs: "

Given a factpull.toml "[extract]\nchunk_chars = \"6000\""
When load_config is called
Then it raises ConfigError whose message starts "extract.chunk_chars: "

Given a factpull.toml "[model]\nprovider = \"openai\""
When load_config is called
Then it raises ConfigError whose message starts "model.provider: "
```
