# AC-TRANS-005

Covers: R-TRANS-001
Kind: generated-test

```gherkin
Given a file "t.vtt" whose bytes are "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Jos\xe9>Ship it.\n" (cp1252)
When read_transcript(path, "sources/t.vtt") is called
Then it returns a conversation with one message whose sender is "speaker:José" and whose text is "Ship it."

Given a file "u.vtt" whose bytes are the same text in UTF-16 LE after the mark "\xff\xfe"
When read_transcript(path, "sources/u.vtt") is called
Then it returns a conversation with one message whose sender is "speaker:José"

Given a file "d.vtt" whose bytes are "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ren\xc3\xa9e>Ship \xff it.\n"
When read_transcript(path, "sources/d.vtt") is called
Then its one message's text is "Ship \udcff it."
```
