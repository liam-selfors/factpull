# AC-CFG-001

Covers: R-CFG-001
Kind: generated-test

```gherkin
Given a temporary directory w holding an empty factpull.toml
When load_config(w) is called
Then the result's sources.paths is [<w>/sources], output.project_dir is
  <w>/model, output.duckdb_path is <w>/factpull.duckdb, extract.chunk_chars
  is 6000, extract.overlap_chars is 400, extract.passes is 2, model.extract_model is
  "claude-sonnet-5-5", connections is [] and workspace is the absolute w

Given w's factpull.toml contains "[sources]\npaths = [\"in\", \"/abs/docs\"]"
When load_config(w) is called
Then sources.paths is [<w>/in, "/abs/docs"]
```
