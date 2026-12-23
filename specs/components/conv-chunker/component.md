---
id: comp-conv-chunker
title: Conversation Chunker
status: draft
owners: [factpull]
depends_on: [comp-fp-records]
realizes: [P-PULL-FACTS]
sealed: false
---

# Conversation Chunker

## Purpose

Renders a source's conversations as one text, a line per message naming who spoke and when, and cuts it into chunks at message boundaries chosen from the content, so an edit changes only the chunks near it, the model sees whole messages with their speakers and every quoted span maps back to one message.

## Scope

**In scope:** the rendered text, chunk boundaries, the map from text ranges to message ids. **Out of scope:** documents that are not conversations (chunker); extracting facts.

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
- Stable chunks (2026-12-23): layout 2 renders labels without counts and cuts at content-defined segment ends; layout 1 kept for cached workspaces.
