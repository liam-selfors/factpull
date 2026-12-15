---
id: comp-conv-records
title: Conversation Records
status: draft
owners: [factpull]
depends_on: []
realizes: [P-READ-SOURCES, P-PULL-FACTS]
sealed: false
---

# Conversation Records

## Purpose

Defines the one shape that email chains, chat threads, meeting transcripts and documents are read into (conversations of messages between participants) and turns it to and from plain JSON, so every later stage treats them alike. A document is a conversation of medium `document` whose messages are its paragraphs and table rows.

## Scope

**In scope:** the data classes in `interface/data/`, JSON round trips, JSON Lines files of conversations. **Out of scope:** reading any source format (email-reader, chat-reader, transcript-reader); extracting facts.

## Definitions

No deltas from `specs/glossary.md`.

## Behavior

See `requirements/`.

## Interfaces

See `interface/`.

## Data

See `interface/data/`.

## Acceptance criteria

See `acceptance/`.

## Non-functional constraints

See `constraints.md`.

## Open questions

None.

## Change log

- Initial draft.
- Medium `document` for PDF, Word and HTML files (2026-12-15).
