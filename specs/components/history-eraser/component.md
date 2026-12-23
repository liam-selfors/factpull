---
id: comp-history-eraser
title: History Eraser
status: draft
owners: [factpull]
depends_on: [comp-history-store]
realizes: [P-BUILD-MODEL]
sealed: false
---

# History Eraser

## Purpose

Removes chosen keys, or every key whose history mentions a name, from the history for good: it previews what would go, and when told to, writes the history afresh without those versions so no erased value stays in the file, and logs only counts of what it erased.

## Scope

**In scope:** name matching, choosing keys, previewing and erasing them from the history. **Out of scope:** the ledger, the claim registry, caches and other files (erase-task), recording history (history-store).

## Definitions

No deltas from `specs/glossary.md`.

## Behavior

See `requirements/`.

## Interfaces

See `interface/`.

## Data

The history store of `history-store`.

## Acceptance criteria

See `acceptance/`.

## Non-functional constraints

See `constraints.md`.

## Open questions

None.

## Change log

- Erasing from the history, D8 (2026-12-23).
