# AC-CHAT-004

Covers: R-CHAT-004
Kind: generated-test

```gherkin
Given an empty temporary directory r, which has no gen subdirectory, and a zip with channels.json [{"id": "C1", "name": "g"}]
  and g/2025-01-01.json [{"type": "message", "user": "U1", "text": "hello", "ts": "1735689600.0"}], and no users.json
When read_slack_export(path, "sources/w.zip", repo_root=r) is called
Then it returns one conversation with one message whose text is "hello" and sender "slack:U1",
  and participants [Participant("slack:U1", "U1", None, None)],
  because conv-records was loaded from the tool root (the parent of the gen directory holding chat_reader.py)
```
