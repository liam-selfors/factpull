# AC-DTASK-009

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given a workspace w whose DuckDB file (created by the test, schema main) has:
  extraction_run (run_id, source_id, pass_no BIGINT, started_at TIMESTAMPTZ) with rows
    ("ra", "a.eml", 1, 2026-12-20 10:00:00+00) and ("rb", "b.eml", 1, 2026-12-20 10:00:00+00);
  observation (observation_id, run_id, claim_key, source_id, message_id, kind, entity_type, entity_name, attribute, value,
    quote, claim_id VARCHAR) with rows, all of kind "attribute", entity_type "contract", entity_name "Alder", attribute
    "value" and claim_key "attribute|contract|alder|value", given here as (observation_id, run_id, source_id, message_id,
    value, quote, claim_id): ("oa", "ra", "a.eml", "m1", "1000", "Alder is 1,000.", "c0"),
    ("ob", "rb", "b.eml", "m2", "10,000", "The Alder contract is 10,000.", "c1") and
    ("oz", "rb", "b.eml", "m9", "5", "5 it is.", "c1");
  message (message_id, sender, sent_at VARCHAR) with rows ("m1", "ann", "2026-01-05") and ("m2", "bo", "2026-01-07");
  and an empty .factpull/ledger directory
When main(["correct", "Alder", "value", "10000", "--source-wrong", "--note", "x", "--workspace", w]) is called
Then it returns 1 and stdout is exactly
  'oa  a.eml  ann  2026-01-05  "Alder is 1,000."  = 1000\n' +
  'oz  b.eml  -  -  "5 it is."  = 5\n' +
  'Name one: factpull correct --id oa ...\n'
  (ob's "10,000" already states 10000)

Given instead message's sent_at column is TIMESTAMPTZ with m1 at 2026-01-05 09:00:00+00 and m2 at 2026-01-07 09:00:00+00,
  and the environment variable TZ is "America/New_York" (applied with time.tzset(), and restored after)
When main(["correct", "Alder", "value", "1200", "--source-wrong", "--note", "x", "--workspace", w]) is called
Then stdout's first line is 'oa  a.eml  ann  2026-01-05T09:00:00Z  "Alder is 1,000."  = 1000'
```
