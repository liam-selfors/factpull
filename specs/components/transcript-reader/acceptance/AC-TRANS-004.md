# AC-TRANS-004

Covers: R-TRANS-004
Kind: generated-test

```gherkin
Given an empty temporary directory r, which has no gen subdirectory, and a file "c.srt" with the text
  "1\n00:00:01,000 --> 00:00:02,000\nCy: Hello\n"
When read_transcript(path, "sources/c.srt", repo_root=r) is called
Then it returns a conversation with one message from "speaker:Cy" whose text is "Hello",
  because conv-records was loaded from the tool root (the parent of the gen directory holding transcript_reader.py)
```
