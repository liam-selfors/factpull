---
id: comp-audio-reader
title: Audio Reader
status: draft
owners: [factpull]
depends_on: [comp-conv-records, comp-transcript-reader]
realizes: [P-READ-SOURCES]
sealed: false
---

# Audio Reader

## Purpose

Reads meeting recordings (WAV, MP3, M4A, FLAC, Ogg, Opus and WebM audio) into one meeting conversation per file by transcribing them on the local machine, so recordings reach the same extraction, evidence and ledger as transcripts. Transcripts are cached by file content, so a rebuild does not transcribe again.

## Scope

**In scope:** local speech to text through a replaceable transcribe function (faster-whisper by default), the transcript cache, segments as messages with time offsets. **Out of scope:** telling speakers apart (every segment's sender is the recording's one participant), video frames, cloud transcription services.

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

## Rationale

A recording is read as a meeting conversation, like a transcript, and its one participant is not a person, like a document's (`D5`).

## Open questions

- Speaker diarization, so that segments get speakers and recordings join parties.

## Change log

- Initial draft (2026-12-20).
