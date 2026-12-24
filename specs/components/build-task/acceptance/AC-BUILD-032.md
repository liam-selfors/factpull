# AC-BUILD-032

Covers: R-BUILD-010
Kind: generated-test

```gherkin
Given a workspace whose [model] provider is "anthropic", whose only source is standup.vtt
  ("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"), FACTPULL_CLAUDE naming an executable script
  that appends a line to calls.log in the test's temporary directory, prints
  '{"type": "result", "is_error": false, "structured_output": {"facts": [], "groups": [], "links": []},
    "usage": {"input_tokens": 3, "cache_creation_input_tokens": 20, "cache_read_input_tokens": 100, "output_tokens": 7}}'
  and exits 0, and a fake dmt whose "test" prints "Tests: 1 passed, 0 failed, 0 errored"
  and whose DuckDB file already has every table the conversation model names, created by the test from the model that
  conversation-pipeline build_conversations returns for standup.vtt with model "m", passes 2,
  ledger_dir a fresh temporary directory, now "2026-01-01T00:00:00Z" and a call returning {"facts": [], "groups": [], "links": []}, using DuckDB types
  VARCHAR for string, BIGINT for bigint, DECIMAL(p,s) for decimal(p,s) and TIMESTAMPTZ for timestamp_tz
When main(["build", "--workspace", w]) is called
Then it returns 0, and, with n the number of lines in calls.log (at least 1), the stdout line just before
  "Build complete" is
  "Model usage: <n> call(s), 0 from the cache; input <3n> uncached, <20n> cache write, <100n> cache read; output <7n>"

When main(["build", "--workspace", w, "--force"]) is called again
Then calls.log still has n lines, and the stdout line just before "Build complete" is
  "Model usage: 0 call(s), <n> from the cache; input 0 uncached, 0 cache write, 0 cache read; output 0 (partial: <n> repl(ies) came from the cache, and what they cost when first made is not counted)"

Given a second such workspace, whose script prints the same reply without "usage"
When main(["build", "--workspace", w2]) is called
Then the stdout line just before "Build complete" ends " (partial: <m> call(s) reported no usage)", m the number of lines
  that build added to calls.log
```
