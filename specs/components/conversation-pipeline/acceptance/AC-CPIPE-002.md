# AC-CPIPE-002

Covers: R-CPIPE-002
Kind: generated-test

```gherkin
Given sources (types.SimpleNamespace with source_id, path, media_type):
    "sources/b.vtt" (text/vtt) holding "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
    "sources/a.csv" (text/csv), and "sources/c.zip" (application/zip) that is not a zip file
  and a stub call that records its calls and returns {"facts": [{"kind": "entity", "entity_type": "action_item",
    "entity_name": "Prepare plan", "quote": "Fred owns the plan", "confidence": 0.9},
    {"kind": "entity", "entity_type": "risk", "entity_name": "x", "quote": "not there", "confidence": 0.9}]}
When build_conversations(sources, model=None, call=stub) is called
Then the stub was not called, and the result has sources 1, conversations 1, messages 1, facts 0, rejected 0 and rejected_by_reason {}

When build_conversations(sources, model="m", call=stub) is called
Then the result has sources 1, conversations 1, messages 1, facts 1, rejected 1 and rejected_by_reason {"span_not_found": 1}
```
