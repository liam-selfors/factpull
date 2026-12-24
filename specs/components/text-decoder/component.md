---
id: comp-text-decoder
title: Text Decoder
status: draft
owners: [factpull]
depends_on: []
realizes: [P-READ-SOURCES]
sealed: false
---

# Text Decoder

## Purpose

Turns the bytes of a text source into text with one rule, so every
reader of JSON, JSON Lines, logs, transcripts, Slack exports and delimited
text treats UTF-8, UTF-16 and cp1252 files the same way, and records each
file it read as something other than UTF-8 so the build can say so.

## Scope

**In scope:** byte-order marks, UTF-16 without a mark, valid, cut-off and
damaged UTF-8, cp1252, the record of non-UTF-8 reads. **Out of scope:**
replacing lone surrogates (`conversation-pipeline` and `table-ingest`);
XML and HTML, which declare their own encoding.

## Definitions

None.

## Behavior

See `requirements/`.

## Interfaces

See `interface/`.

## Data

None.

## Acceptance criteria

See `acceptance/`.

## Non-functional constraints

See `constraints.md`.

## Open questions

None.

## Change log

- Initial draft (2026-12-24).
