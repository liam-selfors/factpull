# AC-TRANS-005

Covers: R-TRANS-001
Kind: generated-test

```gherkin
Given a file "t.vtt" whose bytes are "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Ship \xff it.\n"
When read_transcript(path, "sources/t.vtt") is called
Then it returns a conversation with one message whose text is "Ship \udcff it."
```
