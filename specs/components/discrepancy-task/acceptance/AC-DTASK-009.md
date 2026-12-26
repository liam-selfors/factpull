# AC-DTASK-009

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given the workspace w of AC-DTASK-008
When main(["correct", "Alder", "value", "10000", "--source-wrong", "--note", "x", "--workspace", w]) is called
Then it returns 1 and stdout is exactly
  'oa  a.eml  ann  2026-01-05  "Alder is 1,000."  = 1000\n' +
  'oz  b.eml  -  -  "5 it is."  = 5\n' +
  'Name one: factpull correct --id oa ...\n'
  (ob's "10,000" already states 10000)

Given instead message.sent_at is a TIMESTAMPTZ column with m1 at 2026-01-05 09:00:00+00 and m2 at 2026-01-07 09:00:00+00,
  and the environment variable TZ is "America/New_York" (applied with time.tzset(), and restored after)
When main(["correct", "Alder", "value", "1200", "--source-wrong", "--note", "x", "--workspace", w]) is called
Then stdout's first line is 'oa  a.eml  ann  2026-01-05T09:00:00Z  "Alder is 1,000."  = 1000'
```
