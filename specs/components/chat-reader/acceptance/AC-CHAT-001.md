# AC-CHAT-001

Covers: R-CHAT-001
Kind: generated-test

```gherkin
Given a zip "ws.zip" the test builds with
  channels.json [{"id": "C1", "name": "launch"}],
  users.json [{"id": "U1", "name": "ada", "real_name": "Ada Lovelace", "profile": {"display_name": "", "email": "ada@example.com"}},
              {"id": "U2", "name": "bo", "real_name": "", "profile": {"display_name": "Bo"}}],
  launch/2025-03-01.json [
    {"type": "message", "user": "U1", "text": "Ship Friday? <@U2>", "ts": "1740823200.000100"},
    {"type": "message", "subtype": "channel_join", "user": "U2", "text": "joined", "ts": "1740823100.000000"},
    {"type": "message", "user": "U2", "text": "Yes &amp; done", "ts": "1740823500.000200", "thread_ts": "1740823200.000100"}]
  and launch/2025-03-02.json [
    {"type": "message", "user": "U9", "text": "late reply", "ts": "1740900000.000000", "thread_ts": "1740823200.000100"},
    {"type": "message", "bot_id": "B1", "text": "<https://x.io|build> passed", "ts": "1740899000.000000"}]
When read_slack_export(path, "sources/ws.zip") is called
Then the first conversation's participants are exactly, in order,
  Participant("slack:U1", "Ada Lovelace", "ada@example.com", "ada"), Participant("slack:U2", "Bo", None, "bo")
  and Participant("slack:U9", "U9", None, None)
And no message has the text "joined"

Given a zip holding only "readme.txt", and a file "notes.zip" that is not a zip
When read_slack_export is called on each
Then each raises ChatReadError whose message contains "Slack export"
```
