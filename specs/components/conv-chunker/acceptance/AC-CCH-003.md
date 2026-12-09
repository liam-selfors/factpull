# AC-CCH-003

Covers: R-CCH-003
Kind: generated-test

```gherkin
Given conversation A (source_id "s", conversation_id "c1", title "Launch", medium "email",
    participants [SimpleNamespace(participant_id="ada@x", display_name="Ada")], messages
    [m1 (message_id "m1", sender "ada@x", sent_at "2025-03-01T09:00:00Z", location "message 1", text "Ship\nFriday?"),
     m2 (message_id "m2", sender "bo@x", sent_at None, location "message 3", text "Yes.")])
  and conversation B (source_id "s", conversation_id "c2", title None, medium "chat", participants [],
    messages [m3 (message_id "m3", sender "slack:U1", sent_at None, location "g/d.json message 1", text "ok")]),
  built as types.SimpleNamespace objects with exactly these attributes
  and an empty temporary directory r, which has no gen subdirectory
When chunk_conversations([A], repo_root=r) is called
Then it returns one chunk that is an instance of the Chunk class in the tool root's gen/fp-records/fp_records.py
  (the parent of the gen directory holding conv_chunker.py)
```
