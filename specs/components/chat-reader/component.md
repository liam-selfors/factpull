---
id: comp-chat-reader
title: Chat Reader
status: draft
owners: [factpull]
depends_on: [comp-conv-records, comp-text-decoder]
realizes: [P-READ-SOURCES]
sealed: false
---

# Chat Reader

## Purpose

Reads a Slack workspace export (the `.zip` Slack produces) into conversations: one per channel per day, with thread replies kept in their thread's conversation and Slack's markup turned into plain text.

## Scope

**In scope:** the export's users, channels and daily message files; threads; mentions and links. **Out of scope:** Teams exports and live workspaces (later); files and reactions; extracting facts.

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
