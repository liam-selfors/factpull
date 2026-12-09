# AC-CFG-003

Covers: R-CFG-002
Kind: generated-test

```gherkin
Given a factpull.toml "[extract]\nchunk_chars = 1000\noverlap_chars = 1000"
When load_config is called
Then it raises ConfigError whose message starts "extract.overlap_chars: "

Given a factpull.toml "[extract]\nchunk_chars = 499"
When load_config is called
Then it raises ConfigError whose message starts "extract.chunk_chars: "

Given a factpull.toml "[extract]\nmin_confidence = 1.5"
When load_config is called
Then it raises ConfigError whose message starts "extract.min_confidence: "

Given a factpull.toml "[extract]\npasses = 0", and another with "[extract]\npasses = 6"
When load_config is called on each
Then each raises ConfigError whose message starts "extract.passes: "

Given a factpull.toml "[extract]\npasses = 3"
When load_config is called
Then config.extract.passes is 3

Given a factpull.toml "[output]\ntarget = \"postgres\""
When load_config is called
Then it raises ConfigError whose message starts "output.postgres_url: "
```
