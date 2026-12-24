---
id: comp-transcript-reader
title: Transcript Reader
status: draft
owners: [factpull]
depends_on: [comp-conv-records, comp-text-decoder]
realizes: [P-READ-SOURCES]
sealed: false
---

# Transcript Reader

## Purpose

Reads meeting transcripts in WebVTT and SubRip format, as Zoom, Teams and Google Meet export them, into one conversation per file whose messages are speaker turns with time offsets.

## Scope

**In scope:** cue parsing, timestamps, speaker labels, merging consecutive cues by the same speaker. **Out of scope:** audio and video files (speech to text comes later); extracting facts.

## Definitions

No deltas from `specs/glossary.md`.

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

- Initial draft.
