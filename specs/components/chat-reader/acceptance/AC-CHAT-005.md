# AC-CHAT-005

Covers: R-CHAT-001
Kind: generated-test

```gherkin
Given a zip "ws.zip" the test builds with
  channels.json [{"id": "C1", "name": "launch"}] and
  launch/2025-03-01.json whose bytes are
  "[{\"type\": \"message\", \"user\": \"U1\", \"text\": \"Ship \xff Friday\", \"ts\": \"1740823200.000100\"}]"
When read_slack_export(path, "sources/ws.zip") is called
Then its one message's text is "Ship \udcff Friday"
```
