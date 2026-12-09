# AC-TRANS-003

Covers: R-TRANS-003
Kind: generated-test

```gherkin
Given a file "standup.vtt" with the text
  "WEBVTT\n\nNOTE exported by Zoom\n\n1\n00:00:01.000 --> 00:00:04.000 align:start\n<v Ada Lovelace>We ship Friday.</v>\n\n2\n00:00:04.500 --> 00:00:06.000\n<v Ada Lovelace>Bo owns the release notes.\n\n3\n00:00:07.000 --> 00:00:09.250\nBo: OK &amp; I'll send\nthem Thursday.\n\n00:00:10.000 --> 00:00:11.000\n(laughter)\n"
When read_transcript(path, "sources/standup.vtt") is called
Then it returns a Conversation with conversation_id "sources/standup.vtt", source_id "sources/standup.vtt",
  medium "meeting", title "standup", started_at None
And its messages have message_id "sources/standup.vtt#1", "#2" and "#3" suffixes in order, conversation_id
  "sources/standup.vtt", sent_at None, reply_to None, and location "00:00:01.000", "00:00:07.000" and "00:00:10.000"
And its participants are, in order, Participant("speaker:Ada Lovelace", "Ada Lovelace", None, None),
  Participant("speaker:Bo", "Bo", None, None) and Participant("speaker:unknown", "Unknown speaker", None, None)

When format_offset is called with 0.0, 59.9996 and 3723.5
Then it returns "00:00:00.000", "00:01:00.000" and "01:02:03.500"
```
