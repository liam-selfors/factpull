# AC-LED-003

Covers: R-LED-002
Kind: generated-test

```gherkin
Given an empty temporary directory d, the fact dict f {"kind": "entity", "entity_type": "person", "entity_name": "Zoë",
    "attribute": None, "value": None, "value_type": None, "target_type": None, "target_name": None, "relation": None,
    "evidence": {"source_id": "s", "location": {"start": 0, "end": 3}, "quote": "Zoë", "confidence": 0.9}},
  run r1 {"run_id": "r1", "kind": "extract", "source_id": "s", "content_hash": "h", "model": "m", "prompt_version": "p",
    "pass_no": 1, "output_digest": "d", "started_at": "2026-12-09T10:00:00Z"},
  and observation o1 {"observation_id": observation_id("r1", f), "run_id": "r1", "claim_key": claim_key(f), "fact": f, "message_id": None}
When append(d/"led", [r1], [o1], []) is called
Then observation_id("r1", f) is "d8684ebdfc04ac60"
And the text of d/"led"/"observations.jsonl", read as UTF-8, contains "Zoë" and does not contain "ë" written as an escape
And read(d/"led") == Ledger(runs=[r1], observations=[o1], events=[]) is True,
  and read(d/"led") == Ledger(runs=[r1], observations=[], events=[]) is False
```
