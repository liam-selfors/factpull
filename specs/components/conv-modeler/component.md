---
id: comp-conv-modeler
title: Conversation Modeler
status: draft
owners: [factpull]
depends_on: [comp-fp-records, comp-record-loader, comp-fact-ledger, comp-discrepancy-detector]
realizes: [P-PULL-FACTS, P-BUILD-MODEL]
sealed: false
---

# Conversation Modeler

## Purpose

Turns conversations and the facts pulled from them into tables a business can query: who talked in which conversation and when, every fact with its quote, one row per distinct entity, the links between entities, and one table per entity type (decisions, action items, risks, ...) with a column per attribute. Every value links back to the message it came from.

## Scope

**In scope:** the fixed conversation tables, the fact and entity tables, typed tables per entity type, rows and provenance. **Out of scope:** reading sources and extracting facts (conversation-pipeline); writing or deploying the dmt project.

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
- `conversation.medium` accepts `document` (2026-12-15).
- A typed cell shows its claim's current value, or a person's resolution, with provenance to match; without a ledger, the value said last (D15, 2026-12-24).
