# AC-FX-004

Covers: R-FX-002
Kind: generated-test

```gherkin
Given chunks Chunk(source_id="s", index=0, start=0, end=14, text="Fred owns it. "), Chunk(source_id="s", index=1, start=14, end=28, text="fred owns it. ")
  and a stub call that returns, for each chunk, {"facts": [{"kind": "entity", "entity_type": "action_item",
  "entity_name": "<Prepare Plan for chunk 0, prepare plan for chunk 1>", "quote": "<the chunk's text stripped>", "confidence": 0.9}]}
When extract(chunks, model="m", call=stub) is called
Then it keeps one fact, entity_name "Prepare Plan" with evidence start 0 and end 13,
  and rejects the other as Rejection("s", 1, "duplicate", its item)
And SYSTEM_PROMPT contains "owned_by", "raised_by", "decided_by", "involves", "works_for" and "supersedes", and starts with "You extract facts from text for a business database."
```
