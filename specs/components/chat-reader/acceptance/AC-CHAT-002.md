# AC-CHAT-002

Covers: R-CHAT-002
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
Then it returns two conversations, "C1/2025-03-01" titled "#launch 2025-03-01" and "C1/2025-03-02" titled "#launch 2025-03-02",
  both with medium "chat" and source_id "sources/ws.zip"
And the first holds, in order,
  Message(message_id="C1/1740823200.000100", conversation_id="C1/2025-03-01", sender="slack:U1",
    sent_at="2025-03-01T10:00:00Z", reply_to=None, text="Ship Friday? @Bo", location="launch/2025-03-01.json message 1"),
  Message(message_id="C1/1740823500.000200", conversation_id="C1/2025-03-01", sender="slack:U2",
    sent_at="2025-03-01T10:05:00Z", reply_to="C1/1740823200.000100", text="Yes & done", location="launch/2025-03-01.json message 3")
  and the message "C1/1740900000.000000" from "slack:U9" with reply_to "C1/1740823200.000100"
And the first conversation's started_at is "2025-03-01T10:00:00Z" and its last participant is Participant("slack:U9", "U9", None, None)
And the second holds one message, from "slack:B1", with text "build passed"

When format_ts("1740823200.999999") is called
Then it returns "2025-03-01T10:00:00Z"
```
