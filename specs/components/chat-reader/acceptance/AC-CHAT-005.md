# AC-CHAT-005

Covers: R-CHAT-001
Kind: generated-test

```gherkin
Given a zip "ws.zip" the test builds with
  channels.json [{"id": "C1", "name": "launch"}] and
  launch/2025-03-01.json whose bytes are
  "[{\"type\": \"message\", \"user\": \"U1\", \"text\": \"Caf\xc3\xa9 ship \xff Friday\", \"ts\": \"1740823200.000100\"}]"
When read_slack_export(path, "sources/ws.zip") is called
Then its one message's text is "Café ship \udcff Friday"

Given text-decoder's reset_reads() was called, and a zip "old.zip" like it whose day file's bytes are
  "[{\"type\": \"message\", \"user\": \"U1\", \"text\": \"Jos\xe9 ships\", \"ts\": \"1740823200.000100\"}]" (cp1252)
When read_slack_export(path, "sources/old.zip") is called
Then its one message's text is "José ships"
And text-decoder's reads() holds [path, "launch/2025-03-01.json", "cp1252"]
```
