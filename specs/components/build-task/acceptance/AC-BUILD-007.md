# AC-BUILD-007

Covers: R-BUILD-003
Kind: generated-test

```gherkin
Given a workspace whose [model] provider is "anthropic", whose only source is standup.vtt
  ("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"), FACTPULL_CLAUDE naming an executable script
  that prints '{"type": "result", "is_error": false, "structured_output": {"facts": [{"kind": "entity", "entity_type": "decision",
  "entity_name": "ship Friday", "quote": "ship Friday", "confidence": 0.9}, {"kind": "entity", "entity_type": "risk",
  "entity_name": "x", "quote": "absent", "confidence": 0.9}, {"kind": "entity", "entity_type": "risk", "entity_name": "y",
  "quote": "Friday", "confidence": 0.1}]}}' and exits 0, and a fake dmt whose "test" prints "Tests: 1 passed, 0 failed, 0 errored"
  and whose DuckDB file already has every table the conversation model names, created by the test from the model that
  conversation-pipeline build_conversations returns for standup.vtt with model "m", passes 2,
  ledger_dir a fresh temporary directory, now "2026-01-01T00:00:00Z" and the same facts, using DuckDB types
  VARCHAR for string, BIGINT for bigint, DECIMAL(p,s) for decimal(p,s) and TIMESTAMPTZ for timestamp_tz
When main(["build", "--workspace", w]) is called
Then stdout has the lines
  "Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, 2 rejected (low_confidence 1, span_not_found 1)"
  and "Discrepancies: 0 open, 0 accepted, 0 resolved"
And w/.factpull/ledger/runs.jsonl holds two runs, with pass_no 1 and 2
```
