# AC-CPIPE-001

Covers: R-CPIPE-001
Kind: generated-test

```gherkin
Given sources (types.SimpleNamespace with source_id, path, media_type):
    "sources/b.vtt" (text/vtt) holding "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
    "sources/a.csv" (text/csv), and "sources/c.zip" (application/zip) that is not a zip file
  and a stub call that records its calls and returns {"facts": [{"kind": "entity", "entity_type": "action_item",
    "entity_name": "Prepare plan", "quote": "Fred owns the plan", "confidence": 0.9},
    {"kind": "entity", "entity_type": "risk", "entity_name": "x", "quote": "not there", "confidence": 0.9}]}
When build_conversations(sources, model="m", call=stub) is called
Then is_conversation_source is true for b.vtt and c.zip and false for a.csv
And skipped is [["sources/c.zip", <a message containing "not a Slack export">]]
And the stub was called once (link_supersedes needs two decisions, so it makes no call)
And the "fact" batch has one row whose message_id is "sources/b.vtt#1"
And the model's entity type names include "conversation", "message" and "action_item"
```
