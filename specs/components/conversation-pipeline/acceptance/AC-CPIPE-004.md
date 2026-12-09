# AC-CPIPE-004

Covers: R-CPIPE-004
Kind: generated-test

```gherkin
Given a source (types.SimpleNamespace) "sources/b.vtt" (text/vtt, content_hash "h") holding
    "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
  an empty temporary directory d, and a stub call that records its arguments and returns {"facts": [{"kind": "entity",
    "entity_type": "action_item", "entity_name": "Prepare plan", "quote": "Fred owns the plan", "confidence": 0.9}]}
When build_conversations([source], model="m", call=stub, cache_dir=str(d/"llm"), passes=2, ledger_dir=str(d/"led"),
  now="2026-12-09T11:00:00Z") is called
Then the stub was called twice, with cache_dir str(d/"llm") and then os.path.join(str(d/"llm"), "pass-2")
And the result has facts 1, and its ledger has runs_added 2, observations_added 2, open 0 and open_by_kind {}
And the model's entity type names include "message", "action_item", "extraction_run" and "open_discrepancy"
And d/"led"/"runs.jsonl" holds two runs with pass_no 1 and 2, each with prompt_version equal to prompt_version()

Given the same source, a fresh empty temporary directory e, and a stub that returns that fact on its first call and {"facts": []} after
When build_conversations([source], model="m", call=stub, passes=2, ledger_dir=str(e/"led"), now="2026-12-09T11:00:00Z") is called
Then the result has facts 1, and its ledger has open 1 and open_by_kind {"unstable": 1}

When build_conversations([source], model="m", call=stub) is called
Then its ledger is None

When prompt_version() is called
Then it returns 12 lowercase hex characters, the same on every call
```
