# AC-CPIPE-008

Covers: R-CPIPE-001
Kind: generated-test

```gherkin
Given a cache directory c and a source "sources/m.ogg" (types.SimpleNamespace with source_id, path, media_type "audio/ogg")
  whose file bytes are b"ogg", and the transcript cache file <c>/transcripts/<sha256 hex of b"ogg">-small.json
  holding '[[0.0, 2.0, "Fred owns the plan."]]'
  and a stub call that records its calls and returns {"facts": [{"kind": "entity", "entity_type": "action_item",
    "entity_name": "Prepare plan", "quote": "Fred owns the plan", "confidence": 0.9}]}
When build_conversations([source], model="m", cache_dir=c, call=stub) is called
Then is_conversation_source is true for it, and true for media types "audio/wav", "audio/mpeg", "audio/mp4", "audio/flac"
  and "audio/webm"
And skipped is [], conversations is 1, messages is 1 and facts is 1
And the stub was called once, with a user prompt that contains "[00:00:00.000] speaker: Fred owns the plan."
And the "message" batch has one row whose message_id is "sources/m.ogg#1" and start_seconds is "0.0"
```
