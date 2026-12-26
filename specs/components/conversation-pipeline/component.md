---
id: comp-conversation-pipeline
title: Conversation Pipeline
status: draft
owners: [factpull]
depends_on: [comp-email-reader, comp-chat-reader, comp-transcript-reader, comp-document-reader, comp-audio-reader, comp-conv-chunker, comp-fact-extractor, comp-conv-modeler, comp-ledger-pipeline, comp-correction-ledger, comp-claim-linker]
realizes: [P-PULL-FACTS, P-BUILD-MODEL]
sealed: false
---

# Conversation Pipeline

## Purpose

Runs every conversation source of a build through reading, chunking, fact extraction and modeling, and hands `build` one model fragment and its row batches, so `build` treats email, chat, meetings, recordings and documents as one step.

## Scope

**In scope:** choosing a reader by media type, one chunking and one extraction per source, mapping facts to messages, counts for the build summary. **Out of scope:** deploying and loading (build-task); table sources.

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
- Extraction passes and the fact ledger (milestone 4).
- Claim matching uses the extraction model, call and cache.
- Passes participants, entities and the build's tables to the ledger (2026-12-12).
- Reads PDF, Word and HTML sources through `document-reader` (2026-12-15).
- Reads meeting recordings through `audio-reader` (2026-12-20).
- Stable chunks (2026-12-23): layout 1 kept while every pass is cached, else layout 2.
- Gives the ledger the said time of each message read, D15 (2026-12-24).
- `now` defaults to the clock when it is `None` (2026-12-24).
- Typed table cells follow their claims' current values (D15, 2026-12-24).
- Applies `same` and `different` decisions through `claim-linker`, D24 (2026-12-26).
