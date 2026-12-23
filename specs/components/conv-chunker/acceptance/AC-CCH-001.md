# AC-CCH-001

Covers: R-CCH-001
Kind: generated-test

```gherkin
Given conversation A (source_id "s", conversation_id "c1", title "Launch", medium "email",
    participants [SimpleNamespace(participant_id="ada@x", display_name="Ada")], messages
    [m1 (message_id "m1", sender "ada@x", sent_at "2025-03-01T09:00:00Z", location "message 1", text "Ship\nFriday?"),
     m2 (message_id "m2", sender "bo@x", sent_at None, location "message 3", text "Yes.")])
  and conversation B (source_id "s", conversation_id "c2", title None, medium "chat", participants [],
    messages [m3 (message_id "m3", sender "slack:U1", sent_at None, location "g/d.json message 1", text "ok")]),
  built as types.SimpleNamespace objects with exactly these attributes
When render([A, B], layout=1) is called
Then the text is "== Launch (email)\n[message 1] Ada 2025-03-01T09:00:00Z: Ship Friday?\n[message 3] bo@x: Yes.\n\n== c2 (chat)\n[g/d.json message 1] slack:U1: ok\n"
And the spans are [("m1", 18, 69), ("m2", 69, 92), ("m3", 106, 140)]
```
