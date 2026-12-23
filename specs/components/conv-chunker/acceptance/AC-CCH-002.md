# AC-CCH-002

Covers: R-CCH-002
Kind: generated-test

```gherkin
Given conversation A (source_id "s", conversation_id "c1", title "Launch", medium "email",
    participants [SimpleNamespace(participant_id="ada@x", display_name="Ada")], messages
    [m1 (message_id "m1", sender "ada@x", sent_at "2025-03-01T09:00:00Z", location "message 1", text "Ship\nFriday?"),
     m2 (message_id "m2", sender "bo@x", sent_at None, location "message 3", text "Yes.")])
  and conversation B (source_id "s", conversation_id "c2", title None, medium "chat", participants [],
    messages [m3 (message_id "m3", sender "slack:U1", sent_at None, location "g/d.json message 1", text "ok")]),
  built as types.SimpleNamespace objects with exactly these attributes
When chunk_conversations([A, B], max_chars=72, layout=1) is called
Then it returns render([A, B], layout=1)[0] as the text, and two chunks:
  Chunk(source_id="s", index=0, start=0, end=69, text=text[0:69], page=None) and
  Chunk(source_id="s", index=1, start=69, end=140, text=text[69:140], page=None)

When chunk_conversations([A, B], max_chars=20, layout=1) is called
Then the chunks' (start, end) are (0, 18), (18, 69), (69, 92), (92, 106) and (106, 140)

When chunk_conversations([A, B], layout=1) is called
Then it returns one chunk covering the whole text

When chunk_conversations([]) is called
Then it returns ("", [])

Given a conversation with source_id "other"
When chunk_conversations([A, it]) is called
Then it raises ValueError

When message_at(spans of render([A, B], layout=1), offset) is called for offsets 0, 18, 68, 69, 100 and 139
Then it returns None, "m1", "m1", "m2", None and "m3"
```
