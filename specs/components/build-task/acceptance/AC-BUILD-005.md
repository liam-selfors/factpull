# AC-BUILD-005

Covers: R-BUILD-003
Kind: generated-test

```gherkin
Given a workspace w made with factpull.toml defaults and a t.csv source
When main is called with ["build", "--workspace"], ["build", "extra"] and ["build", "--bogus"]
Then each returns 3, prints nothing to stdout, and prints a line starting "factpull: " to stderr, and the fake dmt log is empty

Given a workspace whose [model] provider is "anthropic", whose only source is standup.vtt
  ("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"), and FACTPULL_CLAUDE naming an executable
  script that prints '{"type": "result", "is_error": true, "result": "Please run /login"}' and exits 1
When main(["build", "--workspace", w]) is called
Then it returns 1, stderr contains "factpull: model call failed (auth): ", and the dmt log is empty
```
