# AC-TRANS-001

Covers: R-TRANS-001
Kind: generated-test

```gherkin
Given a file "standup.vtt" with the text
  "WEBVTT\n\nNOTE exported by Zoom\n\n1\n00:00:01.000 --> 00:00:04.000 align:start\n<v Ada Lovelace>We ship Friday.</v>\n\n2\n00:00:04.500 --> 00:00:06.000\n<v Ada Lovelace>Bo owns the release notes.\n\n3\n00:00:07.000 --> 00:00:09.250\nBo: OK &amp; I'll send\nthem Thursday.\n\n00:00:10.000 --> 00:00:11.000\n(laughter)\n"
When read_transcript(path, "sources/standup.vtt") is called
Then it returns a conversation whose messages have (start_seconds, end_seconds) (1.0, 6.0), (7.0, 9.25) and (10.0, 11.0)

When parse_timestamp is called with "01:02:03.500", "02:03.250", "100:00:00,001" and "1:2"
Then the first three return 3723.5, 123.25 and 360000.001, and the last raises TranscriptReadError

Given a file "a.vtt" whose text is "00:00:01.000 --> 00:00:02.000\nHi\n"
When read_transcript is called on it
Then it raises TranscriptReadError whose message contains "a.vtt"
```
