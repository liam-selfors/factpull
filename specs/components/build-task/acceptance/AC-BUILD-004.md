# AC-BUILD-004

Covers: R-BUILD-001
Kind: generated-test

```gherkin
Given a workspace whose factpull.toml sets [model] provider "none", whose sources folder holds only
  standup.vtt ("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"), and whose DuckDB file
  already has every table the conversation model names (created by the test from the model that conversation-pipeline
  build_conversations returns for the same source with model None and
  ledger_dir a fresh temporary directory)
When main(["build", "--workspace", w]) is called with the fake dmt
Then it returns 0 and stdout's lines start with
  "Read 0 table(s) from 0 source(s); skipped 0 source(s) of other kinds",
  "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected",
  "Discrepancies: 0 open, 0 accepted, 0 resolved" and "Model: <E> entities, <R> relationships -> ", where <E> and <R> are
  the numbers of entity types and relationships in that conversation model (so a new ledger table changes no number
  written here)
And the DuckDB table main.message holds one row whose text is "We ship Friday."
And the dmt log holds "compile", "plan", "apply" and "test" in that order
```
