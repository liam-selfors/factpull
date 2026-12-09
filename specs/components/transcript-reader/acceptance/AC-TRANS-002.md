# AC-TRANS-002

Covers: R-TRANS-002
Kind: generated-test

```gherkin
Given a file "standup.vtt" with the text
  "WEBVTT\n\nNOTE exported by Zoom\n\n1\n00:00:01.000 --> 00:00:04.000 align:start\n<v Ada Lovelace>We ship Friday.</v>\n\n2\n00:00:04.500 --> 00:00:06.000\n<v Ada Lovelace>Bo owns the release notes.\n\n3\n00:00:07.000 --> 00:00:09.250\nBo: OK &amp; I'll send\nthem Thursday.\n\n00:00:10.000 --> 00:00:11.000\n(laughter)\n"
When read_transcript(path, "sources/standup.vtt") is called
Then the messages' senders are "speaker:Ada Lovelace", "speaker:Bo" and "speaker:unknown",
  and their texts are "We ship Friday. Bo owns the release notes.", "OK & I'll send them Thursday." and "(laughter)"

Given a file "b.srt" with the text "1\r\n00:00:00,000 --> 00:00:02,000\r\n12: not a name\r\n\r\n2\r\n00:00:02,000 --> 00:00:03,000\r\n<i></i>\r\n"
When read_transcript(path, "sources/b.srt") is called
Then it returns one message with sender "speaker:unknown" and text "12: not a name"
```
