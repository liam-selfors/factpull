# AC-BUILD-025

Covers: R-BUILD-001
Kind: generated-test

```gherkin
Given a workspace w (duckdb target, [model] provider "none") whose only source is t.csv ("id\n1\n"),
  a fake dmt that logs its first argument, a template with main.t (id INTEGER),
  and one build that returned 0
When, in turn, <w>/.factpull/state.json is deleted, then <w>/.factpull/build.json is deleted,
  then the database file is deleted, and main(["build", "--workspace", w]) is called after each
Then each call returns 0 and does not print "Nothing changed since the last build", and after
  each one the dmt log holds "compile" once more
```
