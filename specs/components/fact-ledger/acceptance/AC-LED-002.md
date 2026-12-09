# AC-LED-002

Covers: R-LED-002
Kind: generated-test

```gherkin
Given an empty temporary directory d and run r1 {"run_id": "r1", "kind": "extract", "source_id": "s", "content_hash": "h",
  "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "d", "started_at": "2026-12-09T10:00:00Z"},
  observations o1 and o2 with observation_ids "o1" and "o2" and run_id "r1", and an event e1 with event_id "e1" and action "opened"
When append(d/"led", [r1], [o1, o2], [e1]) and then append(d/"led", [r1], [o2], [e1]) are called
Then read(d/"led") returns Ledger(runs=[r1], observations=[o1, o2], events=[e1, e1])
And runs.jsonl's only line is json.dumps(r1, ensure_ascii=False, sort_keys=True) + "\n"

Given a ledger directory whose observations.jsonl lines are a valid record, an empty line, and "oops"
When read is called on it
Then it raises LedgerError whose message contains "observations.jsonl" and "3"

When read is called on a directory that does not exist
Then it returns Ledger(runs=[], observations=[], events=[])
```
