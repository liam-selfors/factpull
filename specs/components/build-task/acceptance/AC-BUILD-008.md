# AC-BUILD-008

Covers: R-BUILD-003
Kind: generated-test

```gherkin
Given a workspace w whose [model] provider is "anthropic" and whose only source is standup.vtt
  ("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"), FACTPULL_CLAUDE naming an
  executable script that prints '{"type": "result", "is_error": false, "structured_output": {"pairs": []}}' when its
  --json-schema argument contains "pairs", the same with {"groups": []} when it contains "groups" and with {"links": []} when it
  contains "links", and otherwise counts these extraction calls in a file and prints, on the first one, '{"type": "result", "is_error": false,
  "structured_output": {"facts": [{"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday", "quote": "ship Friday",
  "confidence": 0.9}, {"kind": "entity", "entity_type": "risk", "entity_name": "yellow case", "quote": "the yellow case",
  "confidence": 0.9}]}}' and on later ones the same with only the first fact, and exits 0, and a fake dmt, and a DuckDB file
  that already has every table the conversation model names, created by the test from the model that conversation-pipeline
  build_conversations returns for standup.vtt with model "m", passes 2, ledger_dir a fresh temporary directory and the first
  call's facts, using DuckDB types VARCHAR for string, BIGINT for bigint, DECIMAL(p,s) for decimal(p,s) and TIMESTAMPTZ for timestamp_tz
When main(["build", "--workspace", w]) is called
Then it returns 0 and stdout has the line "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved"
And the DuckDB table main.open_discrepancy holds one row whose entity_name is "yellow case"
```
