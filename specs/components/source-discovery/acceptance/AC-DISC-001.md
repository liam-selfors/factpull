# AC-DISC-001

Covers: R-DISC-001
Kind: generated-test

```gherkin
Given the paths "a/Report.PDF", "b/data.jsonl", "notes.markdown", "x.tar.csv", "README", "photo.png"
When detect_kind is called on each
Then it returns ("text", "application/pdf"), ("tree", "application/x-ndjson"),
  ("text", "text/markdown"), ("table", "text/csv"), None and None respectively

Given the paths "mail/Q1.MBOX", "calls/standup.vtt", "calls/b.srt", "slack/export.zip"
When detect_kind is called on each
Then it returns ("text", "application/mbox"), ("text", "text/vtt"),
  ("text", "application/x-subrip") and ("tree", "application/zip") respectively

Given the paths "rec/Standup.WAV", "a.mp3", "b.m4a", "c.flac", "d.ogg", "e.opus", "f.webm", "g.mp4"
When detect_kind is called on each
Then it returns ("audio", "audio/wav"), ("audio", "audio/mpeg"), ("audio", "audio/mp4"), ("audio", "audio/flac"),
  ("audio", "audio/ogg"), ("audio", "audio/ogg"), ("audio", "audio/webm") and None respectively
```
