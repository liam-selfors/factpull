# AC-FX-001

Covers: R-FX-001
Kind: generated-test

```gherkin
Given chunks Chunk("sources/q1.mbox", 0, 0, 20, "Ada: we ship Friday."), Chunk("sources/q1.mbox", 1, 20, 23, " \n "),
  and a stub call that records its arguments and returns {"facts": []}
When extract(chunks, model="claude-sonnet-5-5", call=stub, cache_dir="/tmp/c") is called
Then the stub was called once, with (SYSTEM_PROMPT, "Source: sources/q1.mbox\n\nAda: we ship Friday.", SCHEMA)
  and keywords model="claude-sonnet-5-5" and cache_dir="/tmp/c"
And it returns ExtractResult(facts=[], rejected=[])
And SCHEMA["properties"]["facts"]["items"]["required"] is ["kind", "entity_type", "entity_name", "quote", "confidence"]
And SYSTEM_PROMPT contains "action_item", "decision" and "copied exactly, character for character"
```
