# Changelog

All notable changes to Factpull are listed here. Factpull follows
[PEP 440](https://peps.python.org/pep-0440/) versions; while it is in
alpha (`0.1.0aN`), any release may change commands, `factpull.toml` or
the tables it builds.

## 0.1.0a1

First alpha release.

### Added
- `factpull init`, `scan`, `build` and `query`: read sources, extract
  facts with evidence, write and deploy a dmt model, and load it.
- Sources: CSV and Excel tables; email (`.eml`, `.mbox`); Slack exports;
  meeting transcripts (`.vtt`, `.srt`); PDF, Word and HTML documents;
  audio recordings with the `audio` extra (local transcription).
- A fact ledger that keeps every observation over time, with
  discrepancies (value conflicts, unstable, superseded, dropped,
  contradictions, cross-source) and `factpull discrepancies` /
  `factpull resolve` to review and settle them.
- Entity resolution across channels: people and parties joined across
  email, chat, meetings, documents and tables.
