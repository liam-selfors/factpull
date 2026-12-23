---
id: comp-erase-task
title: Erase Task
status: draft
owners: [factpull]
depends_on: [comp-fp-config, comp-fact-ledger, comp-claim-identity, comp-history-store, comp-history-eraser]
realizes: [P-BUILD-MODEL]
sealed: false
---

# Erase Task

## Purpose

The `erase` verb: removes one key, or everything that mentions a name, from what Factpull keeps in a workspace (the history, the ledger, the claim registry and the model-reply caches), after a preview that shows what would go and where other copies remain, including the sources it came from.

## Scope

**In scope:** argument handling, the workspace lock, choosing observations, events, history keys and cache files, the preview, erasing in a safe order, the leftovers Factpull can rebuild, and listing other copies. **Out of scope:** editing sources, rebuilding the database (build), how the history is rewritten (history-eraser).

## Definitions

No deltas from `specs/glossary.md`.

## Behavior

See `requirements/`.

## Interfaces

See `interface/`.

## Data

`<workspace>/.factpull/erasures.jsonl`, see the interface.

## Acceptance criteria

See `acceptance/`.

## Non-functional constraints

See `constraints.md`.

## Open questions

None.

## Change log

- `factpull erase`, D8 (2026-12-23).
